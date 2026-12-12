from database import connection, initialise_database
from game import fresh, present, apply
from models import *
from fastapi import FastAPI, HTTPException, Response
from fastapi import Depends
from firebase_authentication import get_current_user
import os
import json
import uuid
import redis 
import sqlite3
import pika
import threading 
import time 
from prometheus_client import Counter, Histogram, start_http_server

redis_client = redis.Redis.from_url(
    os.getenv("REDIS_URL", "redis://redis:6379/0"),
    decode_responses=True
)


# Create the AI Archive API.
app = FastAPI()

http_requests = Counter(
    "api_http_requests_total",
    "Total HTTP requests handled by the API",
    ["method", "route", "status"]
)

http_request_duration = Histogram(
    "api_http_request_duration_seconds",
    "Time spent handling API HTTP requests",
    ["method", "route"]
)

# Record HTTP request counts and durations using route patterns rather than individual IDs.
@app.middleware("http")
async def record_http_metrics(request, call_next):
    started = time.perf_counter()
    status = 500

    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        route_name = getattr(route, "path", "unmatched")

        http_requests.labels(
            method=request.method,
            route=route_name,
            status=str(status)
        ).inc()

        http_request_duration.labels(
            method=request.method,
            route=route_name
        ).observe(time.perf_counter() - started)

# Send the command to the semantic worker and request broker confirmation.
def publish_semantic_request(request):
    parameters = pika.URLParameters(
        os.environ["RABBITMQ_URL"]
    )
    parameters.connection_attempts = 3
    parameters.retry_delay = 2
    parameters.socket_timeout = 5
    parameters.blocked_connection_timeout = 10

    broker_connection = pika.BlockingConnection(parameters)

    try:
        channel = broker_connection.channel()

        channel.queue_declare(
            queue="semantic.requests",
            durable=True
        )
        channel.queue_declare(
            queue="semantic.results",
            durable=True
        )

        channel.confirm_delivery()

        message = {
            "schema_version": "1.0",
            "message_id": str(uuid.uuid4()),
            "correlation_id": request["request_id"],
            "event_type": "semantic.requested",
            "payload": {
                "text": request["text"]
            }
        }

        channel.basic_publish(
            exchange="",
            routing_key="semantic.requests",
            body=json.dumps(message),
            properties=pika.BasicProperties(
                delivery_mode=2,
                content_type="application/json"
            ),
            mandatory=True
        )

    finally:
        if broker_connection.is_open:
            broker_connection.close()

def publish_llm_request(ch, request):
    message = {
        "schema_version": "1.0",
        "message_id": str(uuid.uuid4()),
        "correlation_id": request["request_id"],
        "event_type": "llm.requested",
        "payload": {
            "text": request["text"],
            "semantic_result": request["semantic_result"],
            "game_result": request["game_result"],
            "game_state": request["game_state"]
        }
    }

    ch.basic_publish(
        exchange="",
        routing_key="llm.requests",
        body=json.dumps(message),
        properties=pika.BasicProperties(
            delivery_mode=2,
            content_type="application/json"
        ),
        mandatory=True
    )

# Save the guidance and mark the waiting request as completed.
def handle_llm_result(ch, method, properties, body):
    try:
        message = json.loads(body)
        rid = message["correlation_id"]
        guidance = message["payload"]["message"]

        if (
            not isinstance(guidance, str)
            or not guidance.strip()
            or len(guidance.split()) > 45
        ):
            raise ValueError("Invalid guidance message")

    except (ValueError, KeyError, TypeError) as error:
        print(f"Invalid LLM result: {error}", flush=True)
        ch.basic_nack(
            delivery_tag=method.delivery_tag,
            requeue=False
        )
        return

    try:
        request_key = f"request:{rid}"
        stored_request = redis_client.get(request_key)

        if stored_request is None:
            print(f"No request found for LLM result: {rid}", flush=True)
            ch.basic_ack(delivery_tag=method.delivery_tag)
            return

        request = json.loads(stored_request)
        gid = request["game_id"]

        with redis_client.lock(
            f"game-lock:{gid}",
            timeout=30,
            blocking_timeout=10
        ):
            stored_request = redis_client.get(request_key)

            if stored_request is None:
                ch.basic_ack(delivery_tag=method.delivery_tag)
                return

            request = json.loads(stored_request)

            if request["status"] == "WAITING_FOR_NARRATIVE":
                request["ai_response"] = {
                    "message": guidance.strip()
                }
                request["status"] = "COMPLETED"

                redis_client.set(
                    request_key,
                    json.dumps(request)
                )

        ch.basic_ack(delivery_tag=method.delivery_tag)
        print(f"LLM result handled for {rid}", flush=True)

    except Exception as error:
        print(f"Could not save LLM result: {error}", flush=True)
        time.sleep(1)
        ch.basic_nack(
            delivery_tag=method.delivery_tag,
            requeue=True
        )

# Apply each semantic result once, save the game state, and queue LLM guidance.
def handle_semantic_result(ch, method, properties, body):
    try:
        message = json.loads(body)
        rid = message["correlation_id"]
        semantic_result = message["payload"]
        request_key = f"request:{rid}"

        stored_request = redis_client.get(request_key)

        if stored_request is None:
            print(f"No request found for result: {rid}", flush=True)
            ch.basic_ack(delivery_tag=method.delivery_tag)
            return

        request = json.loads(stored_request)
        gid = request["game_id"]

        with redis_client.lock(
            f"game-lock:{gid}",
            timeout=30,
            blocking_timeout=10
        ):
            stored_request = redis_client.get(request_key)

            if stored_request is None:
                ch.basic_ack(delivery_tag=method.delivery_tag)
                return

            request = json.loads(stored_request)

            if request["status"] == "COMPLETED":
                ch.basic_ack(delivery_tag=method.delivery_tag)
                return

            if request["status"] == "PENDING":
                stored_game = redis_client.get(f"game:{gid}")

                if stored_game is None:
                    print(f"No game found for result: {rid}", flush=True)
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                    return

                game = json.loads(stored_game)

                success, text = apply(
                    game,
                    semantic_result["action"],
                    semantic_result["entities"]
                )

                request.update({
                    "status": "WAITING_FOR_NARRATIVE",
                    "semantic_result": semantic_result,
                    "game_result": {
                        "success": success,
                        "message": text
                    },
                    "game_state": present(game)
                })

                with redis_client.pipeline(transaction=True) as pipe:
                    pipe.set(f"game:{gid}", json.dumps(game))
                    pipe.set(request_key, json.dumps(request))
                    pipe.execute()

            if request["status"] == "WAITING_FOR_NARRATIVE":
                publish_llm_request(ch, request)

        ch.basic_ack(delivery_tag=method.delivery_tag)

    except Exception as error:
        print(f"Semantic result processing failed: {error}", flush=True)
        time.sleep(1)
        ch.basic_nack(
            delivery_tag=method.delivery_tag,
            requeue=True
        )

# Consume worker results and reconnect if the RabbitMQ connection is lost.
def consume():
    while True:
        broker_connection = None

        try:
            parameters = pika.URLParameters(
                os.environ["RABBITMQ_URL"]
            )
            parameters.connection_attempts = 3
            parameters.retry_delay = 2
            parameters.blocked_connection_timeout = 10

            broker_connection = pika.BlockingConnection(parameters)
            channel = broker_connection.channel()

            for queue_name in (
                "semantic.results",
                "llm.requests",
                "llm.results"
            ):
                channel.queue_declare(
                    queue=queue_name,
                    durable=True
                )

            channel.confirm_delivery()
            channel.basic_qos(prefetch_count=1)

            channel.basic_consume(
                queue="semantic.results",
                on_message_callback=handle_semantic_result,
                auto_ack=False
            )
            channel.basic_consume(
                queue="llm.results",
                on_message_callback=handle_llm_result,
                auto_ack=False
            )

            print(
                "API listening on semantic.results and llm.results",
                flush=True
            )
            channel.start_consuming()

        except pika.exceptions.AMQPError as error:
            print(
                f"Result consumer connection failed: {error}",
                flush=True
            )

        finally:
            if (
                broker_connection is not None
                and broker_connection.is_open
            ):
                broker_connection.close()

        time.sleep(3)


# Initialise persistent data and start background result processing.
@app.on_event("startup")
def startup():
    start_http_server(8002)
    initialise_database()

    threading.Thread(
      target=consume,
      daemon=True
    ).start()

# GET /health
# Confirm that the API and its required state service are available.

@app.get("/health")
def check_states():
    redis_client.ping()
    return{
        "status": "healthy",
        "database": "sqlite",
        "authentication": "firebase"
    }

# GET /api/v1/authentication/me
# Return the identity of the authenticated user.

@app.get("/api/v1/authentication/me")
def identites(user: dict = Depends(get_current_user)):
    return {
        "uid": user["uid"],
        "email": user.get("email")
    }

# POST /api/v1/games
# Create a new game owned by the authenticated user and return its initial state.

@app.post("/api/v1/games", status_code=201)
def create_games(user: dict = Depends(get_current_user)):
    gid = str(uuid.uuid4())
    game = fresh(user["uid"])

    redis_client.set(f"game:{gid}", json.dumps(game))

    return {"game_id": gid, **present(game)}

# GET /api/v1/games/{gid}
# Return a game only when it exists and belongs to the authenticated user.

@app.get("/api/v1/games/{gid}")
def return_correct_games(
    gid: str,
    user: dict = Depends(get_current_user)
):
    stored_game = redis_client.get(f"game:{gid}")

    if stored_game is None:
        raise HTTPException(
            status_code=404,
            detail="Game not found"
        )

    game = json.loads(stored_game)

    if game["owner"] != user["uid"]:
        raise HTTPException(
            status_code=403,
            detail="You do not own this game"
        )

    return {"game_id": gid, **present(game)}

# POST /api/v1/games/{gid}/actions
# Accept a player command and create an asynchronous request.
# Return the existing request when the same request_id is submitted again.

@app.post("/api/v1/games/{gid}/actions", status_code=202)
def actions(
    gid: str,
    action: ActionCreate,
    user: dict = Depends(get_current_user)
):
    if not action.text.strip():
        raise HTTPException(
            status_code=422,
            detail="Command cannot be blank"
        )

    stored_game = redis_client.get(f"game:{gid}")

    if stored_game is None:
        raise HTTPException(
            status_code=404,
            detail="Game not found"
        )

    game = json.loads(stored_game)

    if game["owner"] != user["uid"]:
        raise HTTPException(
            status_code=403,
            detail="You do not own this game"
        )

    rid = action.request_id or str(uuid.uuid4())
    request_key = f"request:{rid}"

    with redis_client.lock(
        f"request-lock:{rid}",
        timeout=60,
        blocking_timeout=10
    ):
        existing = redis_client.get(request_key)

        if existing is not None:
            existing_request = json.loads(existing)

            if (
                existing_request["game_id"] != gid
                or existing_request["text"] != action.text
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Request ID already used for a different command"
                )

            return existing_request

        request = {
            "request_id": rid,
            "game_id": gid,
            "text": action.text,
            "status": "PENDING"
        }

        redis_client.set(request_key, json.dumps(request))

        try:
            publish_semantic_request(request)
        except pika.exceptions.AMQPError:
            raise HTTPException(
                status_code=503,
                detail="Command delivery could not be confirmed"
            )

    return request

# GET /api/v1/requests/{rid}
# Return the current state of an action request after checking game ownership.

@app.get("/api/v1/requests/{rid}")
def requests(
    rid: str,
    user: dict = Depends(get_current_user)
):
    stored_request = redis_client.get(f"request:{rid}")

    if stored_request is None:
        raise HTTPException(
            status_code=404,
            detail="Request not found"
        )

    request = json.loads(stored_request)
    stored_game = redis_client.get(
        f"game:{request['game_id']}"
    )

    if stored_game is None:
        raise HTTPException(
            status_code=404,
            detail="Game not found"
        )

    game = json.loads(stored_game)

    if game["owner"] != user["uid"]:
        raise HTTPException(
            status_code=403,
            detail="You do not own this game"
        )

    return request

# GET /api/v1/costs
# Return all service cost records ordered by service name.

@app.get("/api/v1/costs")
def all_records():
    with connection() as c:
        rows = c.execute(
            "Select * FROM microservice_costs ORDER BY service_name"
        ).fetchall()

    return [dict(row) for row in rows]


# POST /api/v1/costs
# Create and return a service cost record; reject duplicate service names.

@app.post("/api/v1/costs", status_code=201)
def create_records(cost: CostCreate):
    try:
        with connection() as c:
            cursor = c.execute(
                """
                INSERT INTO microservice_costs (
                    service_name,
                    description,
                    cost_per_hour,
                    currency,
                    enabled_by_default
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    cost.service_name,
                    cost.description,
                    cost.cost_per_hour,
                    cost.currency,
                    cost.enabled_by_default,
                )
            )

            row = c.execute(
                "SELECT* FROM microservice_costs WHERE id = ?",
                (cursor.lastrowid,)
            ).fetchone()

    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="A cost record with that service name already exists"
        )

    return dict(row)

# PUT /api/v1/costs/{i}
# Partially update an existing cost record and return the resulting record.

@app.put("/api/v1/costs/{i}")
def update_costs(i: int, cost: CostUpdate):
    changes = cost.model_dump(exclude_unset=True)

    if any(value is None for value in changes.values()):
        raise HTTPException(
            status_code=422,
            detail="Cost fields cannot be null"
        )

    with connection() as c:
        existing = c.execute(
            "SELECT * FROM microservice_costs WHERE id = ?",
            (i,)          
        ).fetchone()

        if existing is None:
            raise HTTPException(
                status_code=404,
                detail="Cost record not found"
            )
        
        if changes:
            assignments = ", ".join(
                f"{field} = ?" for field in changes
            )

            c.execute(
                f"""
                UPDATE microservice_costs
                SET {assignments}, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (*changes.values(), i)
            )

        row = c.execute(
            "SELECT * FROM microservice_costs WHERE id = ?",
            (i,)           
        ).fetchone()

    return dict(row)
   

# DELETE /api/v1/costs/{i}
# Delete a cost record.

@app.delete("/api/v1/costs/{i}", status_code=204)
def delete_records(i: int):
    with connection() as c:
        cursor = c.execute(
            "DELETE FROM microservice_costs WHERE id = ?",
            (i,)
        )

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail="Cost record not found"
            )

    return Response(status_code=204)

# POST /api/v1/costs/calculate
# Calculate per-service subtotals and the total cost for the requested duration.

@app.post("/api/v1/costs/calculate")
def calculate_totals(calculation: CostCalculation):
    with connection() as c:
        rows = c.execute(
            "SELECT * FROM microservice_costs ORDER BY service_name"
        ).fetchall()

    records = {row["service_name"]: dict(row) for row in rows}

    if calculation.services is None:
        selected = [
            name for name, record in records.items()
            if record["enabled_by_default"]
        ]
    else:
        selected = list(dict.fromkeys(calculation.services))

    for name in selected:
        if name not in records:
            raise HTTPException(
                status_code=404,
                detail=f"Unknown service: {name}"
            )

    for name, count in calculation.instances.items():
        if name not in selected or count < 1:
            raise HTTPException(
                status_code=422,
                detail="Instance counts must be positive and refer to selected services"
            )

    currencies = {records[name]["currency"] for name in selected}

    if len(currencies) > 1:
        raise HTTPException(
            status_code=422,
            detail="Selected services must use the same currency"
        )

    services = []

    for name in selected:
        record = records[name]
        instances = calculation.instances.get(name, 1)
        subtotal = (
            record["cost_per_hour"]
            * calculation.hours
            * instances
        )

        services.append({
            "service_name": name,
            "cost_per_hour": record["cost_per_hour"],
            "instances": instances,
            "subtotal": round(subtotal, 6)
        })

    return {
        "hours": calculation.hours,
        "currency": next(iter(currencies), "GBP"),
        "services": services,
        "total_cost": round(
            sum(service["subtotal"] for service in services),
            6
        )
    }

# GET /api/v1/carbon
# Return all carbon profiles ordered by service name.

@app.get("/api/v1/carbon")
def get_carbon_profiles():
    with connection() as c:
        rows = c.execute(
            "SELECT * FROM carbon_profiles ORDER BY service_name"
        ).fetchall()

    return [dict(row) for row in rows]

# POST /api/v1/carbon
# Create and return a carbon profile; reject duplicate service names.

@app.post("/api/v1/carbon", status_code=201)
def create_carbon_profiles(profile: CarbonCreate):
    try:
        with connection() as c:
            cursor = c.execute(
                """
                INSERT INTO carbon_profiles (
                    service_name,
                    energy_kwh,
                    carbon_intensity_gco2e_per_kwh,
                    embodied_emissions_gco2e,
                    functional_unit,
                    functional_unit_name,
                    notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profile.service_name,
                    profile.energy_kwh,
                    profile.carbon_intensity_gco2e_per_kwh,
                    profile.embodied_emissions_gco2e,
                    profile.functional_unit,
                    profile.functional_unit_name,
                    profile.notes
                )
            )

            row = c.execute(
                "SELECT * FROM carbon_profiles WHERE id = ?",
                (cursor.lastrowid,)
            ).fetchone()

    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="A carbon profile with that service name already exists"
        )

    return dict(row)

# PUT /api/v1/carbon/{i}
# Partially update an existing carbon profile and return the resulting record.

@app.put("/api/v1/carbon/{i}")
def update_carbon_profiles(i: int, profile: CarbonUpdate):
    changes = profile.model_dump(exclude_unset=True)

    if any(value is None for value in changes.values()):
        raise HTTPException(
            status_code=422,
            detail="Carbon fields cannot be null"
        )

    with connection() as c:
        existing = c.execute(
            "SELECT * FROM carbon_profiles WHERE id = ?",
            (i,)
        ).fetchone()

        if existing is None:
            raise HTTPException(
                status_code=404,
                detail="Carbon profile not found"
            )

        if changes:
            assignments = ", ".join(
                f"{field} = ?" for field in changes
            )

            c.execute(
                f"""
                UPDATE carbon_profiles
                SET {assignments}, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (*changes.values(), i)
            )

        row = c.execute(
            "SELECT * FROM carbon_profiles WHERE id = ?",
            (i,)
        ).fetchone()

    return dict(row)

# DELETE /api/v1/carbon/{i}
# Delete a carbon profile.

@app.delete("/api/v1/carbon/{i}", status_code=204)
def delete_carbon_profiles(i: int):
    with connection() as c:
        cursor = c.execute(
            "DELETE FROM carbon_profiles WHERE id = ?",
            (i,)
        )

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail="Carbon profile not found"
            )

    return Response(status_code=204)

# POST /api/v1/carbon/sci
# Calculate energy, operational emissions, embodied emissions, and SCI.

@app.post("/api/v1/carbon/sci")
def calculate_carbon_profiles(calculation: SCICalculation):
    with connection() as c:
        rows = c.execute(
            "SELECT * FROM carbon_profiles ORDER BY service_name"
        ).fetchall()

    records = {row["service_name"]: dict(row) for row in rows}

    selected = (
        list(records)
        if calculation.services is None
        else list(dict.fromkeys(calculation.services))
    )

    if not selected:
        raise HTTPException(
            status_code=422,
            detail="Select at least one carbon profile"
        )

    for name in selected:
        if name not in records:
            raise HTTPException(
                status_code=404,
                detail=f"Unknown service: {name}"
            )

    unit_names = {
        records[name]["functional_unit_name"] for name in selected
    }

    if len(unit_names) != 1:
        raise HTTPException(
            status_code=422,
            detail="Selected profiles must use the same functional unit name"
        )

    functional_units = calculation.functional_units

    if functional_units is None:
        stored_units = {
            records[name]["functional_unit"] for name in selected
        }

        if len(stored_units) != 1:
            raise HTTPException(
                status_code=422,
                detail="Provide a shared functional_units value"
            )

        functional_units = stored_units.pop()

    services = []

    for name in selected:
        record = records[name]
        operational = (
            record["energy_kwh"]
            * record["carbon_intensity_gco2e_per_kwh"]
        )

        services.append({
            "service_name": name,
            "energy_kwh": record["energy_kwh"],
            "operational_emissions_gco2e": operational,
            "embodied_emissions_gco2e":
                record["embodied_emissions_gco2e"]
        })

    energy = sum(s["energy_kwh"] for s in services)
    operational = sum(
        s["operational_emissions_gco2e"] for s in services
    )
    embodied = sum(
        s["embodied_emissions_gco2e"] for s in services
    )

    return {
        "services": services,
        "energy_kwh": energy,
        "operational_emissions_gco2e": operational,
        "embodied_emissions_gco2e": embodied,
        "functional_units": functional_units,
        "functional_unit_name": next(iter(unit_names)),
        "sci": (operational + embodied) / functional_units
    }


