# Demozoo

## AI contribution policy

The demoscene is a community that celebrates craftsmanship in code. While Demozoo's goal is to support that creative work rather than be an example of it, it fundamentally belongs to the community, and has a responsibility to represent that community to the outside world. It can only succeed by sharing the values of the community, including in its approach to AI.

None of the code that makes up the operational codebase of the website shall be AI authored. We ask contributors to respect our wishes and refrain from submitting pull requests written in whole or part by generative AI. Small-scale code autocompletion such as GitHub Copilot - where the output is in response to human-written code, not plain-language prompting - is permitted. AI agents may be used for tasks such as debugging and security auditing, provided that their output is used only for informational purposes and no code that they produce ends up in the codebase.

AI may be used for scripts and maintenance tasks that run externally to the website itself, such as finding alternatives for broken links or setting up developer instances. Wherever such scripts are committed to the Demozoo git repository, AI usage will be clearly marked in the commit log. AI will never be used to directly make decisions about changes to the database - all proposed changes must be reviewed by a human.

## Developer installation

It's possible to run Demozoo a number of different ways, but work has been done to facilitate running it rather smoothly in either Vagrant or Docker.

First, [clone](https://docs.github.com/en/github/creating-cloning-and-archiving-repositories/cloning-a-repository) this very repository to a folder on your hard drive:

```bash
git clone https://github.com/demozoo/demozoo.git
cd demozoo
```

### Vagrant

After installing [Vagrant](https://www.vagrantup.com/) and [VirtualBox](https://www.virtualbox.org/), bring up Demozoo as follows:

```bash
vagrant up
```

This will download an Ubuntu Jammy64 image, install dependencies, and fetch the latest public export of the Demozoo database. To start up the site:

```bash
vagrant ssh
# then within the Vagrant VM:
./manage.py runserver 0.0.0.0:8000
```

Alternatively you may need to run :

```bash
python ./manage.py runserver 0.0.0.0:8000
```
    
The site will now be available at http://localhost:8000/.

### Docker

> [!WARNING]
> Installation under Docker is experimental and work in progress.
> Currently front-end assets (CSS and SVG icons) are not built automatically -
> these must be built manually after installation.

After installing [Docker Desktop](https://www.docker.com/products/docker-desktop), you can bring up Demozoo by typing the following:

```bash
cp .docker/.env.example .docker/.env
docker-compose up
```

This will download the [`postgres:14-bullseye`](https://hub.docker.com/layers/library/postgres/14-bullseye/images/sha256-95c6dbe36bbe193c1eedcbed98a643cc5b92295a20f4c768d1335ecab39114d8?context=explore) and [`python:3.10`](https://hub.docker.com/layers/library/python/3.10/images/sha256-1c26c25390307b64e8ff73e7edf34b4fbeac59d41da41c08da28dc316a721899?context=explore) images and bootstrap the database with data from the latest Demozoo export.

Booting up the first time will take quite a while, as the database import is large, so be patient. The error messages logged from `demozoo-web` during the import can be ignored. When the import is done, `Running the server on http://localhost:8000` should be printed to the console. You should then be able to visit `http://localhost:8000` in a web browser of your choice.

The data files from Postgres are by default stored in the `.docker/db/pgdata` directory. If you want to wipe the database clean, simply delete that folder.

## Rebuilding indices for the database

If you want to work with the search feature, you have to rebuild your database indices first:

```bash
./manage.py reindex
```

This will take a *long* time, but you only need to do it once.

## Creating an admin user

All account passwords in the public database export are blanked, so you'll need to create a new account to log in. To create a superuser account:

```shell
./manage.py createsuperuser
```

and enter the account details when prompted.

## Other common tasks

Rebuild front-end assets (CSS, SVG icons):

```shell
npm run build
```

Set up a watcher to auto-rebuild front-end assets when source files change:

```shell
npm run watch
```

Run the test suite:

```shell
make test
```

Generate a test coverage report:

```shell
make coverage
```

Run the linter to check for code style / formatting issues:

```shell
make lint
```

Run the code formatter:

```shell
make format
```

Install pre-commit hooks to apply formatting and linting automatically before commits:

```shell
pre-commit install
```

## Batteries not included

The procedure above gives you a basic working Demozoo installation, but several features are unavailable due to needing additional configuration:

* file uploads (Amazon S3)
* screenshot processing
* background tasks (scene.org spidering, fetching screenshots from graphics releases...)

Instructions for these will be forthcoming, at least when someone asks for them :-)

## Background tasks

Background tasks are handled by [Celery](https://docs.celeryq.dev/) using [Redis](https://redis.io/) as the backend. You will need to set up Redis to run on localhost port 6379, and Demozoo will use database number 0 - any other setup will require overriding `REDIS_URL` in demozoo/settings/base.py.

To start a worker running:

```shell
# with the demozoo virtualenv active
celery -A demozoo worker --loglevel=INFO --time-limit=300 --concurrency=2 -Q fasttrack,celery
```

`fasttrack` is a separate queue for tasks that should be prioritised, such as processing uploaded screenshots (where the task is triggered by user action, and we want users to receive quick feedback on task completion).

To purge queued tasks:

```shell
celery -A demozoo purge -Q fasttrack,celery
```

To run the `celerybeat` task scheduler:

```shell
celery -A demozoo beat --schedule=/path/to/demozoo-celerybeat-schedule --loglevel=INFO
```

Gasman <matt@west.co.tt> - https://twitter.com/gasmanic
