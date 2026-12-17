# Celery Setup and Usage
---

## Table of Contents

- [1. The One-Time Setup Cycle](#1-the-one-time-setup-cycle)
- [2. The Development & Runtime Cycle](#2-the-development--runtime-cycle)
- [3. Operations and Monitoring](#3-operations-and-monitoring)
- [Sources](#sources)

---

## 1. The One-Time Setup Cycle
**1. Install core packages** (*celery* and *redis*) and export them to ```requirements.txt``` file.

**2. Add the message broker** (*Redis*) and a worker service to ```docker-compose.yml``` file alongside the Django service.
* *command:* ```celery [GLOBAL OPTIONS] worker [WORKER OPTIONS]```

| Flag | Long Form | Placement | Description | Example |
| :---: | :---: | :---: | :---: | :---: |
| -A | &#8209;&#8209;app | Global | Tells Celery which module or package contains your Celery instance (app) | celery -A dcelery worker |
| -l | &#8209;&#8209;loglevel | Worker | Sets console logging verbosity (DEBUG, INFO, WARNING, ERROR, CRITICAL). INFO shows task start, completion, and return values | worker -l info |
| -Q | &#8209;&#8209;queues | Worker | Tells the worker which comma-separated queues to consume from (default is "celery") | worker -Q emails,default |
| -b | &#8209;&#8209;broker | Global | Overrides CELERY_BROKER_URL from the command line | celery -A dcelery -b redis://localhost:6379/0 |
| - | &#8209;&#8209;result&#8209;backend | Global | Overrides CELERY_RESULT_BACKEND on startup | celery -A dcelery &#8209;&#8209;result-backend redis://localhost:6379/0 |
| -c | &#8209;&#8209;concurrency | Worker | Number of concurrent worker processes/threads (defaults to CPU core count). | worker -c 2
| -B | &#8209;&#8209;beat | Worker | Embeds the Celery Beat scheduler inside the worker process | worker -B
| -E | &#8209;&#8209;events | Worker | Sends real-time task lifecycle events to the broker | worker -E
| -O | &#8209;&#8209;optimization | Worker | Applies an optimization profile. -O fair prevents a worker from hoarding long-running tasks when multiple workers are idle | worker -O fair
| -n | --hostname | Worker | Sets a custom node name (%h expands to hostname, %n to name). Required when running multiple worker containers so Flower and logs tell them apart | worker -n emails@%h |

**3. Configure Celery settings** in ```project_name/settings.py``` (with the ```CELERY_``` prefix) or in a dedicated config module. At minimum: 
```python 
CELERY_BROKER_URL = "redis://redis:6379/0"
``` 
```python
CELERY_RESULT_BACKEND = "redis://redis:6379/0"
```

 * ```CELERY_BROKER_URL``` and ```CELERY_RESULT_BACKEND``` point Celery to the two storage systems that handle task delivery (inbox) and task outcomes (outbox). 
    * The message broker is the intermediary between the Django web container (the producer) and the Celery worker container (the consumer). Django does not talk directly to Celery. Instead, Django formats that call into a JSON message and pushes it into a queue inside the broker. The Celery worker continuously listens to the queue, pops the message off, and runs the Python function. If the Celery worker is busy or restarting, the broker holds the queued messages safely until a worker is free to process them.
    * By default, Celery tasks are fire-and-forget: once a worker finishes running a function, its return value is discarded unless a result backend is configured. When ```CELERY_RESULT_BACKEND``` is set, the worker writes the task's lifecycle status and return value (or Python traceback if it raised an exception) keyed by the task's UUID (```task_id```). 
    * *(Optional)*: ```CELERY_RESULT_EXPIRES=x``` - expire stored results after ```x``` seconds. It sets the TTL (default: `86400 seconds / 24 hours`) for stored task metadata and return values (`celery-task-meta-<task_id>`) written to `CELERY_RESULT_BACKEND`

**4. Create ```project_name/celery.py```**
* This file is central entry point for the Celery application. 
* **Core Initialization & Configuration Loading**
    * Set default Django settings module for the celery CLI
    ```python
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project_name.settings")
    ```
    * Create a Celery app instance (name usually matches the project name)
    ```python
    app = Celery("project_name")
    ```
    * Load the settings from Django's ```settings.py``` (keys starting with CELERY_)
    ```python
    app.config_from_object("django.conf:settings", namespace="CELERY")
    ```
    Alternatively, load from a standalone module (```celery_config.py``` for example)
    ```python
    app.config_from_object("project_name.celery_config")
    ```

* **Direct Configuration Overrides**
```app.conf.update``` - set or override any Celery conmfiguration directly in ```celery.py``` instead of ```settings.py```
    * Example:
    ```python
    app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        result_expires=3600,
    )
    ```

* **Task Autodiscovery**
Controls how Celery finds ```tasks.py``` files across the project.
    * Standard: scanning all ```INSTALLED_APPS``` for ```tasks.py```
    ```python
    app.autodiscover_tasks()
    ```
    * Custom filename: scans ```INSTALLED_APPS``` for the given related name instead of ```tasks.py```
    ```python
    app.autodiscover_tasks(related_name="examples")
    ```
    * Explicit package list: only scan specific packages/apps
    ```python
    app.autodiscover_tasks(packages=["orders", "notifications"])
    ```

* **Task Routing & Queue Definitions**
Instead of sending each task to the default celery queue, there could be defined named queues and routed specific apps or tasks to dedicated workers

```python
from kombu import Queue

app.conf.task_default_queue = "default"

app.conf.task_queues =  (
    Queue("default"),
    Queue("high_prio"),
    Queue("reports"),
)

app.conf.task_routes = {
    "notifications.tasks.*": {"queue": "high_prio"},
    "reports.tasks.generate_pdf": {"queue": "reports"},
}
```

> #Note
>`kombu` is a Python messaging library that provides high-level, broker-agnostic interface for message systems like Redis and RabbitMQ. It's goal is to simplify messaging in Python by abstracting the differences between various message brokers.
>
> Key features:
> 1. High-level abstractions:
>   - ```Connection``` - manages broker connections
>   - ```Producer``` - publishes messages
>   - ```Consumer``` - receives messanges
>   - ```Exchange``` - routes messages
>   - ```Queue``` - stores messages
> 2. Automatic serialization, encoding, and compression of message payloads
> 3. Pluggable transports allow switching brokers by changing only the connection URL
> 4. In-memory transport for testing
    
* **Periodic Beat Schedules**
Defining ```app.conf.beat_schedule``` directly in ```project_name/celery.py``` keeps your recurring job definitions right next to your Celery application setup rather than mixing them into Django's ```settings.py```

```python
# project_name/celery.py
from datetime import timedelta
from celery.schedules import crontab, solar

app.conf.beat_schedule = {
    "generate-daily-invoices": {
        # 1. REQUIRED: Full dotted import path of the registered task
        "task": "billing.tasks.generate_invoices",

        # 2. REQUIRED: When to run (float seconds, timedelta, crontab, or solar)
        "schedule": crontab(hour=2, minute=0),

        # 3. OPTIONAL: Positional and keyword arguments passed to the task
        "args": ("daily",),
        "kwargs": {"send_email": True, "dry_run": False},

        # 4. OPTIONAL: Execution & routing options (same kwargs as .apply_async())
        "options": {
            "queue": "reports",
            "expires": 3600,  # Discard task if no worker picks it up within 1 hour
            "priority": 5,
        },
    },
}
```

*Key Fields Explained*
*  `"task"`: Must match the exact task name registered under `[tasks]` when the worker boots (for example, `"core.tasks.cleanup_sessions"`). If there is a typo here, Beat will still push the message to Redis on schedule, and the worker will log `Received unregistered task of type ...`.
* `"schedule"`: Accepts four types of schedule objects:
    * Float / Int (300.0): Runs every N seconds.
    * `datetime.timedelta(minutes=5)`: Cleaner, self-documenting way to write fixed intervals.
    * `crontab(...)`: Runs at specific wall-clock times (e.g., `crontab(hour=3, minute=0)`).
    * `solar(...)`: Runs based on sunrise/sunset at specific coordinates (e.g., `solar("sunset", 42.6977, 23.3219)`).
* `"args"` & `"kwargs`": Static JSON-serializable arguments passed into the task every time Beat triggers it.
* `"options"`: Any valid `.apply_async()` parameter. Setting `"expires"` is particularly important for frequent periodic tasks: if the worker goes down for an hour, `"expires": 300` prevents a backlog of 12 stale 5-minute health pings from flooding the worker all at once when it recovers.

*Celery Beat itself never executes tasks - it is strictly a lightweight clock/scheduler*

> #Note
>`crontab` and `solar` are Celery Beat schedule classes imported from celery.schedules that define when periodic tasks run, abstracting away manual timer loops and calendar math.
>
>Key features:
>1. `crontab` (Wall-clock & calendar scheduling):
> * `minute` — 0–59, lists ("0,30"), or steps ("*/15")
> * `hour` — 0–23 or ranges ("9-17")
> * `day_of_week` — 0–6 (0/7 = Sunday) or names ("mon-fri")
> * `day_of_month` — 1–31 (e.g., 1 or "1,15")
> * `month_of_year` — 1–12 or names ("jan-dec", "*/3")
>2. `solar` (Astronomical / sun-based scheduling):
> * Triggers tasks relative to the sun's position at given (latitude, longitude) coordinates
> * Supported events: `sunrise`, `sunset`, `dawn_astronomical`, `dawn_nautical`, `dawn_civil`, `dusk_civil`, `dusk_nautical`, `dusk_astronomical`, `solar_noon`
> * Automatically shifts execution times throughout the year as daylight hours change
> 3. Timezone & DST awareness:
> * Evaluates schedules against `CELERY_TIMEZONE` (default `UTC`) and adjusts automatically for Daylight Saving Time transitions
> 4. Seamless `beat_schedule` integration:
> * Plugs directly into the "schedule" key of `CELERY_BEAT_SCHEDULE` / `app.conf.beat_schedule` alongside `"task"`, `"args"`, `"kwargs"`, and `"options"`

**5. Expose the app in `project_name/__init__.py`**
```python
#project_name/__init__.py
from .celery import app as celery_app
``` 
so Django loads the Celery instance on boot and binds `@shared_task` decorators to it 

**6. Build and start the containers**
```
docker-compose up -d --build
```
and confirm the worker banner prints `celery@... ready`. with the registered tasks (if any) listed under `[tasks]`.

**7. Security of Broker & Backend URLs**
Anyone who can connect to the broker can inject arbitrary tasks or read sensitive payloads (tokens, PII, user data). To prevent such events it is good practice to:
* *Never hardcode credentials*: Read `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND` exclusively from environment variables or a secrets manager (never commit passwords in `settings.py` or `docker-compose.yml`)
* *Authenticate & isolate the broker*: Configure Redis authentication (requirepass or Redis ACLs with least-privilege users) and keep Redis on a private Docker network
* *Encrypt traffic in transit*: Use TLS schemes (`rediss://:password@host:6380/0?ssl_cert_reqs=required` or `amqps://...`) whenever workers and brokers communicate across hosts or cloud networks. 
Standard `redis://` and `amqp://` send everything—including the broker password and task arguments (user emails, tokens, or sensitive payloads) - as readable plain text over the network.
Adding the extra 's' (`rediss://` or `amqps://`) wraps the connection in TLS encryption (the same security used by HTTPS)
* *Lock down serialization*: Explicitly set `CELERY_TASK_SERIALIZER = "json"` and `CELERY_ACCEPT_CONTENT = ["json"]`. Never accept pickle - compromised broker access with pickle enabled leads directly to Remote Code Execution (RCE) on your workers

> #Note
> `pickle` is Python's native format that can serialize almost any Python object—custom classes, functions, datetime objects, and nested structures—into a binary byte stream and reconstruct the exact Python object in the worker. 
>Unlike JSON, which is purely passive text data, a pickle payload is effectively a miniature program (a sequence of bytecode instructions for Python's pickle virtual machine).
>When a Celery worker calls `pickle.loads()` on an incoming Redis message, Python executes the instructions embedded inside that byte stream to rebuild the object—including importing Python modules and calling functions (such as `os.system`) before your task function even starts running

* *Protect Flower*: Always place Flower behind `--basic_auth` (or an internal VPN/reverse proxy with OAuth) and never expose port `5555` to the public internet, since Flower displays task arguments and allows revoking or terminating tasks

---

## 2. The Development & Runtime Cycle

**1. Write the tasks**
Create `tasks.py` inside an app listed in `INSTALLED_APPS`, decorate the function with `@shared_task`, and pass primitive JSON-serializable arguments (e.g. `user_id: int`) instead of a full Django model object.

> #Note
>`@shared_task` is a decorator from celery that turns a standard Python function into an asynchronous Celery task without hardcoding a reference to a specific Celery app instance (`app = Celery(...)`).
>It is the standard way to define tasks inside reusable Django apps (`orders/tasks.py`, `notifications/tasks.py`) so the apps stay decoupled from the main project folder.
>
>`@app.task` is a decorator bound directly to a specific Celery application instance (`app = Celery(...)`). Unlike `@shared_task`, which dynamically attaches to whichever Celery app happens to be active in the current process, `@app.task` hardwires the task directly into that exact app object's task registry (`app.tasks`).
>
> **`@app.task` vs. `@shared_task`**
> | Aspect | @app.task | @shared_task |
> | :---: | :---: | :---: |
> | Binding | Tightly coupled to one specific `app` instance | Decoupled - binds lazily to whichever `Celery` instance is active |
> | Circular Import Risk | High inside Django apps (`orders/tasks.py` imports `project_name.celery.app` while `celery.py` runs `autodiscover_tasks()`) | None - only imports `from celery import shared_task` |
> | Best Use Cases | - Diagnostic tasks inside `project_name/celery.py` itself (`debug_task`) <br> - Standalone Python scripts without Django <br> - Projects running multiple separate Celery apps in the same codebase | - All standard Django app tasks (`app/tasks.py`) <br> - Reusable third-party Django packages |

* *Acknowledgment Behavior*: Acknowledgment ("ack") is the signal a worker sends to the broker confirming a message can be deleted from the queue

| Setting | When Ack Happens | Behavior on Worker Crash |
| :---: | :---: | :---: |
|(Default) <br> `acks_late=False`| Immediately on pickup, before the task code runs | Task is permanently lost (broker already deleted it) |
| `acks_late = True` | After the task finishes executing | If the broker connection drops mid-task, the broker re-delivers the task to another worker |
| `task_reject_on_worker_lost = True` | Used alongside `acks_late = True` | Re-queues the task if a child worker process is killed unexpectedly (e.g., Linux OOM `SIGKILL`) while the parent worker stays alive |

Exceptions still acknowledge the task. With `acks_late = True`, if your task raises an unhandled Python exception, Celery marks the task `FAILURE` and still acknowledges it. Late ack protects against infrastructure crashes—not code exceptions (retries handle exceptions)

* *Task Reties*: Celery offeres two ways to retry failed tasks:
    * `autoretry_for` - Best for standard transient errors where every matching exception follows the same backoff rule (e.g., `autoretry_for=(requests.Timeout, requests.ConnectionError)`)
    * `self.retry()` - Requires `bind=True`. Use this when retry decisions depend on inspecting the exception or response (for example, honoring an HTTP `429` Retry-After header or retrying HTTP `5xx` while failing fast on `4xx`)

>#Note
>Passing `bind=True` to `@shared_task` or `@app.task` injects the Celery `Task` instance itself as the first argument (`self`) of your function. This gives your task direct access to execution metadata (like `self.request.id` and `self.request.retries`) as well as control methods such as `self.retry()` and `self.update_state()`.

**2. Restart the worker container**
Because Celery workers do not auto-reload Python files by default, restart the worker whenever you create or edit `tasks.py`:
```docker-compose restart celery```

**3. Enqueue the task from Django (Producer)**
Trigger the task asynchronously from a view, signal, or Celery Beat schedule. If calling it after creating or updating a database record, use `delay_on_commit()` or `transaction.on_commit()` so the worker never reads uncommitted data:

```python
# your_app/views.py
from .tasks import send_receipt_email

def checkout_view(request):
    order = Order.objects.create(...)
    # Enqueues only after the DB transaction commits
    send_receipt_email.delay_on_commit(order.id)
    return JsonResponse({"status": "queued"})
```

**4. Broker -> Worker execution (Consumer)**
Behind the scenes, three things happen in milliseconds:
* Django (Producer) serializes `{"task": "app_name.tasks.example_email_send_task", "args": [42]}` into JSON and pushes it onto the Redis queue.
* Django immediately returns the HTTP response to the user without waiting for the email to send.
* Celery (Worker) pops the message from Redis, executes `example_email_send_task(42)` in the background, and retries automatically if a transient error occurs

**5. Track status & results (Result Backend)**
Once finished, the worker writes the final state (`SUCCESS`, `FAILURE`, or `RETRY`) and return value to `CELERY_RESULT_BACKEND` (Redis or `django-celery-results`). You can check progress anywhere in Django or monitor it live in Flower (`http://localhost:5555`):

```python
from celery.result import AsyncResult

result = AsyncResult(task_id)
print(result.state)   # "PENDING" -> "STARTED" -> "SUCCESS"
print(result.result)  # "Receipt sent for order 42"
```

---

## 3. Operations and Monitoring

**1. Enable Live Observability with Flower**
* Add `flower` to `requirements.txt` and rebuild the Docker image
* Start the worker with `-E` (`--events`) so it publishes real-time task state transitions (`task-received`, `task-started`, `task-succeeded`, `task-failed`) to Redis
* Add a flower container in `docker-compose.yml` protected with `--basic_auth`

```yml
flower:
    build: .
    command: celery -A project_name flower --port=5555 --basic_auth=admin:changeme
    ports:
      - "5555:5555"
    environment:
      - CELERY_BROKER_URL=redis://redis:6379/0
      - CELERY_RESULT_BACKEND=redis://redis:6379/1
    depends_on:
      - redis
      - celery_worker
```

Monitoring in Flower `(http://localhost:5555`):
* Workers tab: Online/offline status, active task count, and average load.
* Tasks tab: Live execution state, arguments, runtimes, and full Python exception tracebacks.
* Broker tab: Queue depths (if a queue grows steadily, your workers are falling behind incoming traffic).

**2. Separate Celery Beat from Workers**
Split Beat into its own single container:
```yml
celery_beat:
    build: .
    command: celery -A dcelery beat -l info
    volumes:
      - .:/usr/src/app
    depends_on:
      - redis
```

If workers are scaling horizontally (`docker-compose up -d --scale celery_worker=3`) while `-B` is embedded, all 3 workers run Beat simultaneously and enqueue every `crontab` task 3 times. Keeping one `celery_beat` container guarantees single-schedule dispatch

**3. Isolate Queues & Tune Worker Flags**
Prevent slow background jobs (PDF exports, video processing, CSV imports) from blocking fast user-facing tasks (password resets, OTP emails)
* Split Queues:
```yml
worker_fast:
  build: .
  command: celery -A app_name worker -l info -E -Q high_prio,default -n fast@%h -c 4

worker_slow:
  build: .
  command: celery -A app_name worker -l info -E -O fair -Q reports -n slow@%h -c 2
```
* Prevent task hoarding (-O fair): By default, workers prefetch multiple tasks per child process (worker_prefetch_multiplier = 4). Passing -O fair assigns tasks one at a time as child processes finish

**4. Monitoring Failures & Retries**
Relying solely on container logs means failures go unnoticed until users complain. There are tools that could be layerd to help this problem:
* *Error tracking (Sentry)*: Enabling `sentry_sdk.integrations.celery.CeleryIntegration()` to automatically report unhandled exceptions, stack traces, task IDs, arguments, and Beat check-ins (missed cron alerts).

> #Note
>
>Sentry is an application monitoring and error-tracking platform (available as a hosted cloud service or self-hosted via Docker) that catches crashes, performance bottlenecks, and silent background failures before users report them. sentry-sdk is the official Python library installed inside your Django and Celery containers that sends events to Sentry over HTTPS using a project DSN (Data Source Name - a unique URL telling sentry-sdk which server and project should receive captured error events).
>Key features:
> * Automatic error tracking & context:
>   * Calling `sentry_sdk.init(dsn=...)` early on startup (e.g., in `settings.py`) captures unhandled exceptions and groups identical errors into deduplicated issues
>   * Records full stack traces with local variables, HTTP request headers/URLs, affected users (when enabled), and breadcrumbs leading up to the crash
>   * Hooks into Python's logging module (recording INFO logs as breadcrumbs and sending ERROR logs as events by default)
> * Django & Celery integration:
>   * Auto-instruments Django views, middleware, ORM queries, signals, and templates alongside Celery workers when those packages are installed
>   * Propagates distributed traces (`propagate_traces=True` by default) from Django requests into the Celery tasks they trigger, linking worker failures back to the originating request
>   * Supports Celery Beat cron monitoring (when configured) to alert if a scheduled job crashes, runs too long, or misses its expected start time
>* Performance tracing, profiling, & manual APIs:
>   * Measures slow API endpoints, slow SQL queries, transaction spans, and function-level CPU flame graphs
>   * Provides `sentry_sdk.capture_exception()` for handled try/except blocks, `sentry_sdk.logger` for structured logs
>* Role alongside Flower:
>   * Flower handles live Celery operations (active workers, queue depths, revoking tasks); Sentry handles persistent error history, root-cause debugging, and alerting across both Django and Celery

* *Celery signals*: automatic event hooks - just like Django signals. Whenever something important happens to a task, Celery broadcasts an event, and a small function could be attached in `project_name/celery.py` to react to it automatically across all tasks (without copying logging or alert code into every `@shared_task`)

| Signal | When it fires |
| :---: | :---: |
| `tast_retry` | A task hit an error and scheduled a retry |
| `task_failure` | A task crashed permanently (ran out of retries or hit a non-retryable error) |
| `task_revoked` | A task was cancelled or terminated before finishing |

---

## Sources

* CELERY: [docs.celeryq.dev](https://docs.celeryq.dev/)
* SENTRY: [docs.sentry.io](https://docs.sentry.io/)
* PICKLE: [pickle docs](https://docs.python.org/3/library/pickle.html)