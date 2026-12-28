# donna-cli

Donna on the command line. Say what you need to do, and Donna finds the time.

This is only the part you type into and look at.
[donna-server](https://github.com/annyman/donna-server) does everything else, and has to be running.

**The rule:** all logic lives in donna-server. This repo only draws what the server sends and passes on
what you type. It never reads a date, checks a value, picks a task or works out a time by itself.

## In your own words

```
donna "study physics 2h by friday"
donna "gym every mon, wed and fri at 6pm for 1h"
donna "remind me to call mum tomorrow at 11"
donna "move gym to 7"
donna "didn't finish physics"
donna "what's on thursday?"
donna "clear everything after 3 tomorrow, except gym"
donna "undo"
```

On its own, `donna` shows today. You never need more than this.

A task "at 6" is **fixed**: Donna never moves or splits it. Every other task is **pre-emptive**: it
goes into a pool that Donna moves and splits to fit around the fixed ones. Say "at 6 but movable" to
get 6 only if it fits. So you can wake up, list everything, and get a timetable:

```
donna "gym 1h after 1pm, drawing 1h, 3d modelling 4h max 1h at a time, mini-project 2h"
```

When the day doesn't go to plan, say so, and the rest is arranged again from that moment:

```
donna "having lunch now, 40 min"
donna "taking a break"              # and later: donna "i'm back"
donna "i need 30 more minutes for drawing"
donna "i did nothing since 3"
donna "i only did drawing"
donna "i can work till 11 today"
```

## Exact commands

These do everything the web UI does. They don't use a model, except `voice`, so they work at once
and offline.

| Command | What it does |
|---|---|
| `donna add` | A form with every option, which shows where the task would go before you save |
| `donna add Physics --length 2h --by fri` | The same in one line. All options: `donna add --help` |
| `donna edit TASK` | The form filled in, or give options. `--by none` takes a value away |
| `donna move TASK fri 6pm` | A day, a time, or both |
| `donna pin TASK`, `unpin` | Make it fixed where it is, or pre-emptive |
| `donna cancel TASK` | `--all` drops the whole routine. So does `edit --all` change it |
| `donna done [TASK]` | |
| `donna missed [TASK] --left 30m` | Without `--left`, you did none of it |
| `donna more 30m [TASK]` | |
| `donna break [20m] [NAME]`, `back` | Without a length, it lasts until `donna back` |
| `donna plan [DAY] [--days 3]` | Also `donna plan week` |
| `donna now`, `list`, `show TASK` | |
| `donna voice` | Speak, then check the form before it is saved |
| `donna waiting` | Sentences saved for when a model works. `retry`, or `forget ID` |
| `donna undo` | |

`TASK` is a name, part of one, or an id from `donna list`. `done`, `missed` and `more` mean what you're
doing now if you leave it out. `add`, `edit` and `move` take `--preview` to only show what would happen.

If what follows a command isn't clear, such as `donna move gym to 7`, the server reads it as a sentence.

## Install on Fedora

First [donna-server](https://github.com/annyman/donna-server#install-on-fedora). Then:

```
git clone https://github.com/annyman/donna-cli
cd donna-cli
uv tool install --editable .
```

If your shell can't find `donna`, run `uv tool update-shell` and open a new terminal.

If the server isn't at `http://localhost:4747`, set `DONNA_PORT`, or `DONNA_URL` for another PC.

## When something looks wrong

Add `--dev` to see what each model was asked and answered, and full errors. Your key is never shown,
but your sentences and calendar entries are.

```
donna --dev "study physics 2h by friday"
```

## Development

```
DONNA_SERVER_DIR=../donna-server uv run pytest -n auto
uv run ruff check .
```

Most tests run the real server, with stand-ins for the models. They need its folder, after `uv sync`
there, and are skipped without it.

## License

[MIT](LICENSE)
