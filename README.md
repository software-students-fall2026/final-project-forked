[![lint-free](https://github.com/software-students-fall2026/final-project-forked/actions/workflows/lint.yml/badge.svg)](https://github.com/software-students-fall2026/final-project-forked/actions/workflows/lint.yml)
[![ml-ci](https://github.com/software-students-fall2026/final-project-forked/actions/workflows/ml-ci.yml/badge.svg)](https://github.com/software-students-fall2026/final-project-forked/actions/workflows/ml-ci.yml)
[![web-app-ci](https://github.com/software-students-fall2026/final-project-forked/actions/workflows/web-app-ci.yml/badge.svg)](https://github.com/software-students-fall2026/final-project-forked/actions/workflows/web-app-ci.yml)
[![build-and-deploy](https://github.com/software-students-fall2026/final-project-forked/actions/workflows/build-and-deploy.yml/badge.svg)](https://github.com/software-students-fall2026/final-project-forked/actions/workflows/build-and-deploy.yml)

# Forked

Forked is a web app that turns photos of rooms into furniture stickers. Upload a photo of a room and the app finds the furniture in it, labels each piece, and cuts it out as a sticker. You can fix the results by moving, resizing, renaming or deleting boxes, or by drawing new ones. Your rooms are saved to your gallery, and you can browse rooms other people have shared. In the decorator, you can place anyone's stickers onto a room photo and download the result.

**Try it live: [http://107.170.42.11/](http://107.170.42.11/)**

## Container Images

- [Web app](https://hub.docker.com/r/shuowu6529/forked-web-app)
- [ML client](https://hub.docker.com/r/shuowu6529/forked-ml-client)

## Team Members

- [Shuo Cao](https://github.com/ShuoWu6529)
- [Jack Jiang](https://github.com/jack-k-jiang)
- [Ronald Szeto](https://github.com/ronaldszeto)
- [Eric Wu](https://github.com/ew2725)
- [Ruikun Xu](https://github.com/xuruikun)

## How it works

Forked runs in three Docker containers on a shared network.

| Container | Folder | What it does |
| --- | --- | --- |
| `web-app` | `web-app/` | Serves the pages, handles user accounts, stores room photos, and saves your edits to detected objects. |
| `ml-client` | `machine-learning-client/` | Uses MediaPipe to find objects in a room photo, groups them into categories, and cuts each one out as a sticker with a transparent background. |
| `mongo` | Official `mongo` image | Stores accounts, room photos, detected objects, stickers, and edits. |

When you upload a photo, the web app sends it to the ML client. The ML client keeps objects it finds with at least 35% confidence, skips people and pets, cuts a sticker for each object, and saves the results to MongoDB. The web app saves the original photo, so when you move a box or draw a new one, it can ask the ML client to cut a new sticker from the same photo.

## Installation & Start

### Requirements

- [Git](https://git-scm.com/downloads) to clone the repository.
- [Docker Desktop](https://www.docker.com/products/docker-desktop/). Start Docker before running the app.
- Internet access for the first Docker build.
- A photo of a room in `.jpg`, `.jpeg`, `.png` or `.webp` format.

### Starting the app

1. Clone the repository.

   ```bash
   git clone https://github.com/software-students-fall2026/final-project-forked.git
   cd final-project-forked
   ```

2. Build and start the containers.

   ```bash
   docker compose up --build
   ```

3. [Open Forked](http://localhost:5000) when the web app is listening.

### Using Forked

1. Choose **Register** and create an account. Adding an email is optional, but you need one to reset a forgotten password.
2. On the home page, choose a room photo and click **Submit**. The app draws a box around each object it finds and lists them beside the photo.
3. Fix the results if needed. Click a box to select it, then drag it to move it or drag its corner to resize it. Change the selected object's label or category, or click **Delete selected**. Click **Add object** and drag on the photo to box something the app missed. Click **Save changes** when you're finished.
4. Open **My Gallery** to see your rooms. Open a room to see its photo and stickers, and select stickers to delete them.
5. Open **Public Gallery** to browse everyone's rooms, or **Users** to see other people's profiles.
6. On a room's page, click **Decorate**. Click stickers in the tray to add them to the photo, then move, resize, rotate, flip, swap or delete them. Click **Download PNG** to save the result.

### Stopping the app

Press `Ctrl+C` if Docker Compose is running in the foreground. Run the following command from the repository root to remove the containers and keep the database.

```bash
docker compose down
```

Add `--volumes` only when you want to permanently erase the local database.

## Configuration

Docker Compose starts with the defaults below. To customize them, copy [.env.example](.env.example) to `.env`, then run `docker compose up -d` to apply any changes.

| Variable | Default | Purpose |
| --- | --- | --- |
| `MONGO_URI` | `mongodb://localhost:27017/` | Database address when developing locally without docker containers for web-app and ml-client. |
| `ML_CLIENT_URL` | `http://localhost:6700` | ML API base URL when running developing locally without docker containers for web-app and ml-client. |
| `WEB_APP_PORT` | `5000` | Port for the web app. |
| `ML_CLIENT_PORT` | `27017` | Host port for MongoDB. The containers connect to port 27017 inside Docker Compose. |
| `MONGO_PORT` | `6700` | Port for the ML client. |
| `SECRET_KEY` | A development key | Flask session-signing key. Use a private key for shared deployments. |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | Unset | Email account that sends password reset links. When unset, the link is printed in the web app's logs instead. |
| `MAIL_SERVER`, `MAIL_PORT` | `smtp.gmail.com`, `587` | Mail server for password reset emails. |

To make your own `SECRET_KEY`, run `python -c "import secrets; print(secrets.token_hex(32))"` and use the output. Keep real keys and email passwords out of Git.

## Database

MongoDB starts automatically with Docker Compose and creates collections as you use the app. The app can start with an empty database, and no starter data is needed. The detection models are included in `machine-learning-client/models/`.

| Collection | Contents |
| --- | --- |
| `users` | Usernames, password hashes, and optional emails |
| `predictions` | One document per uploaded room, with its objects, boxes, categories, confidence scores, and stickers |
| `corrections` | Every edit to a detected object, before and after |
| `room_photos.files`, `room_photos.chunks` | The original room photos |

Run the following command to inspect the predictions collection in `myappdb` while the containers are running.

```bash
docker compose exec mongo mongosh myappdb --eval "db.predictions.find({}, {'items.image': 0}).toArray()"
```

Replace `predictions` with another collection name to inspect that collection. The `{'items.image': 0}` part leaves out the sticker images, which are long.

## Development

Each subsystem has its own [Pipenv](https://pipenv.pypa.io/) environment and uses Python 3.15.

### Run without Docker Compose

1. Start MongoDB in a standalone container.

   ```bash
   docker run --name forked-mongo-dev -d -p 127.0.0.1:27017:27017 -v forked-mongo-dev-data:/data/db mongo:latest
   ```

2. Create `.env` in the repository root with the following contents, and set your own `SECRET_KEY`.

   ```
   MONGO_URI=mongodb://localhost:27017/
   ML_CLIENT_URL=http://localhost:6700
   SECRET_KEY=replace-with-your-own-key
   ```

3. Start the ML client in one terminal from the repository root.

   ```bash
   cd machine-learning-client
   pipenv sync --dev
   pipenv run python client.py
   ```

4. Start the web app in a second terminal from the repository root.

   ```bash
   cd web-app
   pipenv sync --dev
   pipenv run python app.py
   ```

5. [Open Forked](http://localhost:5000).

### Tests

Run each block from the repository root. Each subsystem needs at least 80% test coverage to pass CI.

**Web app**

```bash
cd web-app
pipenv sync --dev
pipenv run coverage run --source=. -m pytest tests/
pipenv run coverage report --omit="tests/*"
```

**ML client**

```bash
cd machine-learning-client
pipenv sync --dev
pipenv run coverage run --source=. -m pytest tests/
pipenv run coverage report --omit="tests/*"
```

### Formatting and linting

Run these commands inside `web-app/` or `machine-learning-client/` before opening a pull request.

```bash
pipenv run black .
pipenv run pylint *.py tests/*.py
```