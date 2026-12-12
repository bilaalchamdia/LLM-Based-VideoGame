# AI Archive

A browser-based text adventure using FastAPI, Firebase authentication,
Redis, RabbitMQ, a semantic worker and an Ollama game guide. The project
also includes service cost and carbon calculations and system monitoring
through Prometheus and Grafana.

Developed as part of the Cloud Computing for AI module at King's College London.

## Overview

The player explores an archive, collects items and recovers three fragments
to reach the exit. Commands are entered in natural language through the
browser interface. An AI guide provides responses using game knowledge
and validated results.

The application runs as a collection of containerised services managed
through Docker Compose.

| Component | Purpose |
|---|---|
| FastAPI | REST API, authentication checks and game engine |
| Firebase | Email/password authentication and ID tokens |
| Redis | Game state and request records |
| RabbitMQ | Asynchronous communication between services |
| Semantic worker | Action classification using Sentence Transformers |
| LLM worker and Ollama | Knowledge retrieval and AI-generated guidance |
| SQLite | Service cost records and carbon profiles |
| Nginx | HTML, CSS and JavaScript frontend |
| Prometheus and Grafana | Metrics collection and monitoring dashboard |
| pytest | Automated system tests |

## Requirements

Install [Docker Desktop](https://www.docker.com/products/docker-desktop/)
(macOS or Windows), or Docker Engine with Docker Compose v2 (Linux).
[Git](https://git-scm.com/downloads) is needed if cloning the repository.

A Google account is required to set up Firebase. Internet access is
required for initial container builds, model downloads and authentication.
Allocate sufficient RAM and disk space to Docker for the AI models.
Python and Ollama run inside Docker and do not need separate installation.

## Downloading the project

On GitHub, select **Code → HTTPS** and copy the repository URL.

```bash
git clone YOUR_REPOSITORY_URL
```

Replace `YOUR_REPOSITORY_URL` with the copied URL and enter the downloaded
directory. Alternatively, select **Code → Download ZIP** and extract it.

Run the following setup and deployment commands from the project directory
containing `docker-compose.yaml`.

## Firebase setup

The private Firebase credentials and local environment configuration
are not included in the repository. Each installation must use its own
Firebase project.

### Create a Firebase project

1. Open the [Firebase Console](https://console.firebase.google.com/).
2. Create a project.
3. Open **Authentication → Get started**.
4. In **Sign-in method**, enable **Email/Password** and save.
5. Under Authentication settings, add `localhost` to the authorised
   domains if it is not already listed.

### Backend credentials

1. Open **Project settings → Service accounts**.
2. Select **Generate new private key** and download the JSON file.
3. Rename it to `firebase_credentials.json`.
4. Place it in the project root, alongside `docker-compose.yaml`.

The API mounts this file read-only at `/app/firebase_credentials.json`.
Never upload the JSON file or its private key to GitHub.

See the [Firebase Admin SDK setup guide](https://firebase.google.com/docs/admin/setup).

### Frontend configuration

Register a web app in the same Firebase project under **Project settings →
General → Your apps**. Copy the web app's Firebase configuration from the
Firebase console.

Create the local frontend configuration from the example file:

```bash
cp frontend/firebase-config.example.js frontend/firebase-config.js
```

On Windows PowerShell, use:

```powershell
Copy-Item frontend/firebase-config.example.js frontend/firebase-config.js
```

Open `frontend/firebase-config.js` and replace the placeholders with the
values provided by Firebase.

```javascript
export const firebaseConfig = {
  apiKey: "YOUR_API_KEY",
  authDomain: "YOUR_PROJECT_ID.firebaseapp.com",
  projectId: "YOUR_PROJECT_ID",
  storageBucket: "YOUR_STORAGE_BUCKET",
  messagingSenderId: "YOUR_MESSAGING_SENDER_ID",
  appId: "YOUR_APP_ID"
};
```

Keep the named export `firebaseConfig` because the frontend imports it.
Use the exact project values from Firebase, including the storage bucket
if supplied. The frontend and backend must use the same Firebase project.

See the [Firebase web setup guide](https://firebase.google.com/docs/web/setup).

## Environment configuration

Copy `.env.example` to `.env` in the project root.

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

The following settings are used by the supplied Docker Compose
configuration. Populate the local file with these values if the
example contains empty settings.

```dotenv
RABBITMQ_URL=amqp://guest:guest@rabbitmq:5672/
REDIS_URL=redis://redis:6379/0
OLLAMA_URL=http://ollama:11434
OLLAMA_CHAT_MODEL=llama3.2:3b
OLLAMA_EMBED_MODEL=nomic-embed-text
SEMANTIC_MODEL=sentence-transformers/all-MiniLM-L6-v2
SEMANTIC_CONFIDENCE_THRESHOLD=0.35

# Optional: required for authenticated system tests
TEST_FIREBASE_API_KEY=
TEST_USER_EMAIL=
TEST_USER_PASSWORD=
TEST_OTHER_EMAIL=
TEST_OTHER_PASSWORD=
```

| Setting | Purpose |
|---|---|
| RABBITMQ_URL | Connects services to the RabbitMQ broker |
| REDIS_URL | Connects the API to Redis |
| OLLAMA_URL | Internal address of the Ollama service |
| OLLAMA_CHAT_MODEL | Language model used for the AI guide |
| OLLAMA_EMBED_MODEL | Embedding model used for knowledge retrieval |
| SEMANTIC_MODEL | Model used to classify player commands |
| SEMANTIC_CONFIDENCE_THRESHOLD | Confidence threshold for action classification |

The hostnames rabbitmq, redis and ollama are Docker Compose service names.
Keep them unchanged for the supplied local deployment. The test settings
can remain empty for normal gameplay; their setup is explained under
Optional tests.

The local `.env`, `firebase_credentials.json` and
`frontend/firebase-config.js` files must not be committed. The example
configuration files contain only safe defaults and placeholders.

## Deployment

Before starting, check that the three local configuration files exist:

- `.env`
- `firebase_credentials.json`
- `frontend/firebase-config.js`

Run from the directory containing `docker-compose.yaml`:

```bash
docker compose build
docker compose up
```

Keep the terminal running after `docker compose up`. Use a second terminal
for tests and diagnostic commands. Press Ctrl+C in the startup terminal to
stop the services.

Alternatively, run in the background:

```bash
docker compose up --build -d
```

The LLM worker automatically pulls the configured chat and embedding
models. First startup requires internet access and may take several
minutes or longer. The semantic worker also downloads its model on
first startup.

Check service status and startup logs with:

```bash
docker compose ps
docker compose logs --tail=50 api semantic-worker llm-worker
```

Wait for both workers to finish preparing their models before playing.
A healthy API does not by itself confirm that the workers are ready.

## Access

Published ports listen on the host's loopback address. When running
locally, open the addresses below directly. When accessing a remote VM,
forward the relevant ports through VS Code SSH.

| Component | Address |
|---|---|
| Game frontend | http://localhost:8080 |
| API documentation | http://localhost:8000/docs |
| API health | http://localhost:8000/health |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |

A fresh Grafana installation uses admin/admin and prompts for a new
password. An existing Grafana volume retains the password already set.

## Playing

Register or sign in using an account from your configured Firebase
project. Start a new game and use commands to navigate through the archive.

### Commands

Type a command into the console and press Send.

| Action | Examples |
|---|---|
| Inspect the room | `look around` |
| Check inventory | `show inventory` |
| Request a hint | `give me a hint` |
| Move through a displayed exit | `move north`, `move south`, `move east`, `move west` |
| Collect an item | `take the access card`, `take fragment 1`, `take fragment 2`, `take fragment 3` |
| Use an item | `use the access card` |

Movement depends on the current room's exits and locked routes.
Items must be present before they can be collected.
The Look, Inventory and Ask AI buttons provide shortcuts.

Wait for each response before submitting another command or
starting a new game.

## Architecture and request processing

```mermaid
flowchart TD
    Frontend["Frontend / Nginx"] --> API["FastAPI / game engine"]
    Frontend --> Firebase["Firebase Authentication"]
    API --> Firebase
    API <--> Redis["Redis"]
    API <--> SQLite["SQLite"]
    API <--> RabbitMQ["RabbitMQ"]
    RabbitMQ <--> Semantic["Semantic worker"]
    RabbitMQ <--> LLM["LLM worker"]
    LLM <--> Ollama["Ollama"]
    Knowledge["Game knowledge documents"] --> LLM
    API -. Metrics .-> Prometheus["Prometheus"]
    Semantic -. Metrics .-> Prometheus
    LLM -. Metrics .-> Prometheus
    Exporters["Redis and RabbitMQ exporters"] -. Metrics .-> Prometheus
    Prometheus --> Grafana["Grafana"]
```

The API queues commands through RabbitMQ. The semantic worker identifies
the action and relevant entities, the game engine validates and applies
it, and the LLM worker provides guidance using retrieved knowledge and
validated game data.

Requests progress through PENDING, WAITING_FOR_NARRATIVE and COMPLETED.
The LLM does not directly modify game state. The frontend polls the API
for completed results.

## API

Interactive API documentation is available at http://localhost:8000/docs.

| Method | Endpoint |
|---|---|
| GET | `/health` |
| GET | `/api/v1/authentication/me` |
| POST | `/api/v1/games` |
| GET | `/api/v1/games/{gid}` |
| POST | `/api/v1/games/{gid}/actions` |
| GET | `/api/v1/requests/{rid}` |
| GET / POST | `/api/v1/costs` |
| PUT / DELETE | `/api/v1/costs/{i}` |
| POST | `/api/v1/costs/calculate` |
| GET / POST | `/api/v1/carbon` |
| PUT / DELETE | `/api/v1/carbon/{i}` |
| POST | `/api/v1/carbon/sci` |

Game and identity endpoints require a Firebase ID token in the
`Authorization: Bearer <token>` header.

Cost and carbon endpoints manage configured values and calculate
estimated service costs and Software Carbon Intensity (SCI).
They do not report live cloud billing or measured emissions.

## Data storage

Redis stores game state and request records.

SQLite stores cost records and carbon profiles at `/data/cloud_ai.db`
inside the API container. The `./data:/data` bind mount stores this file
at `data/cloud_ai.db` on the host and preserves it when the container
is recreated.

There is no need to download or commit the database. The API automatically
creates its tables and initial records on startup. Keep the local
`data/` directory out of Git.

The ollama_data volume stores downloaded models.
The grafana_data volume stores Grafana settings.

## Monitoring

Prometheus configuration is stored in `monitoring/prometheus.yml`.
The exported dashboard is `monitoring/dashboard.json`.

Files under `monitoring/provisioning` automatically configure Grafana's
Prometheus data source and AI Archive Monitoring dashboard.

Open http://localhost:3000 and select **Dashboards → AI Archive Monitoring**.
Worker timing graphs may be empty until game commands are processed.

To check scrape availability, open http://localhost:9090, enter `up`
in the query box and execute the query. Five targets should appear with
value 1, meaning Prometheus successfully scraped each metrics endpoint.

Prometheus scrapes every 15 seconds:

| Target | Internal metrics address |
|---|---|
| API | api:8002 |
| Semantic worker | semantic-worker:8003 |
| LLM worker | llm-worker:8004 |
| Redis exporter | redis-exporter:9121 |
| RabbitMQ exporter | rabbitmq-exporter:9419 |

The dashboard displays API request rates and response times, service
availability, queued messages, worker processing counts, semantic
processing time, LLM guidance time and generation fallback counts.

API response time measures HTTP handling, not the full asynchronous
command pipeline. LLM guidance timing includes retrieval and generation.
Worker counters reset when their processes restart.

The dashboard is provisioned from files. To retain dashboard changes,
update `monitoring/dashboard.json`; UI changes are not written back to it.

## Security

Firebase ID tokens authenticate game and request operations.
Token verification checks revocation, and ownership checks prevent users
from accessing another user's games and requests.

Firebase service-account credentials are mounted read-only. Keep private
credentials, local databases and test passwords out of public repositories.

The frontend, API, Prometheus and Grafana bind to 127.0.0.1.
Redis, RabbitMQ, Ollama, exporters and worker metrics have no published
host ports. Remote access uses SSH port forwarding.

Application endpoints use HTTP. SSH encrypts the forwarded connection
between the user's computer and a remote VM; application-level HTTPS
is not configured. Docker network traffic is not encrypted by this setup.

Cost and carbon endpoints currently permit unauthenticated access,
including changes to records. RabbitMQ uses its development guest
credentials. This deployment is intended for local development and
demonstration and is not hardened for public internet deployment.

## Optional tests

These tests are not required to deploy or use the application.

Create two distinct email/password users in the Firebase project's
Authentication user list. Set the following values in your local `.env`:

```dotenv
TEST_FIREBASE_API_KEY=YOUR_FIREBASE_WEB_API_KEY
TEST_USER_EMAIL=YOUR_FIRST_TEST_USER_EMAIL
TEST_USER_PASSWORD=YOUR_FIRST_TEST_USER_PASSWORD
TEST_OTHER_EMAIL=YOUR_SECOND_TEST_USER_EMAIL
TEST_OTHER_PASSWORD=YOUR_SECOND_TEST_USER_PASSWORD
```

The API key must be the web API key from the configured Firebase project
(the same apiKey used in firebase-config.js). Both users must exist in
that project. Separate users are needed for ownership tests.

With the application running and both AI workers ready, execute from
the project directory in a second terminal:

```bash
docker compose build tests
docker compose --profile test run --rm --no-deps tests
```

The tests cover authentication, ownership, cost/carbon operations,
calculations, validation, request idempotency and a complete game
playthrough.

The final coursework README reports 17 tests passed and all five
Prometheus scrape targets reporting up = 1 at the time of submission.
Run the checks above to verify a new installation.

## Troubleshooting

| Problem | Check |
|---|---|
| Missing configuration | Create the local .env, firebase_credentials.json and frontend/firebase-config.js files. |
| Login or authentication fails | Check that both Firebase configuration files belong to the same project, and that Email/Password authentication is enabled. |
| Game commands time out | Confirm both workers have finished loading their models and inspect their logs. |
| Model downloads fail | Check internet access, disk space and the model names in .env. |
| Port is already in use | Stop the conflicting application or adjust the host port in Compose. |
| Monitoring graphs are empty | Submit game commands and check the Prometheus targets using up. |
| Tests fail at login | Check the five test variables and ensure the two test accounts exist in Firebase. |

After changing `.env`, run `docker compose up -d` to apply configuration
changes. After changing the frontend Firebase configuration, rebuild
the image using `docker compose up --build -d frontend`.

## Stopping

```bash
docker compose down
```

The SQLite database and named model/Grafana volumes are retained.
Redis is not configured with a named volume; game and request state
may be lost when containers are removed.

Do not use `docker compose down -v` unless you intend to delete the
project's Docker-managed volumes.

## Project context

This project was developed using the supplied Cloud Computing for AI
coursework materials as a starting point. My work involved backend
API development, integration of cloud services, software testing
and debugging in a Linux-based development environment.

**Bilaal Chamdia**  
BSc Artificial Intelligence with a Year in Industry  
King's College London — expected graduation 2029
