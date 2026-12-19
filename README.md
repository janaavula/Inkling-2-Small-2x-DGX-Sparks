# Inkling 2 Small on two NVIDIA DGX Sparks

Run Thinking Machines' [Inkling 2 Small](https://huggingface.co/thinkingmachines/Inkling-2-Small) (594B parameters, 17B active, open weights, Apache 2.0) locally on two DGX Sparks, and try it as a private portfolio analyst that answers questions about a brokerage database by calling tools.

Inkling 2 Small is a mixture-of-experts model with image input and adjustable reasoning effort. See [Thinking Machines' announcement](https://thinkingmachines.ai/news/inkling-2-small/).

> **Want a model that fits on one Spark?** The same portfolio example runs on Meta's Muse Glimmer 1.5 (30B) with a single DGX Spark and stock vLLM: [janaavula/Muse-Glimmer-1.5-DGX-Spark](https://github.com/janaavula/Muse-Glimmer-1.5-DGX-Spark). This repo follows that one's layout, and the portfolio database and the 10 questions are identical, so the two results can be compared.

## Does it fit on one or two Sparks?

Not with the official weights. They are 393 GB; one Spark has 128 GB of memory and two have 256 GB, so the official checkpoint fits on neither. Running it unchanged takes four Sparks (see [swbiggart/inkling2-sparks](https://github.com/swbiggart/inkling2-sparks)).

This repo runs a smaller community build on two Sparks instead:

| | |
|---|---|
| Checkpoint | [Mia-AiLab/Inkling-2-Small-EXL3-2.55bpw](https://huggingface.co/Mia-AiLab/Inkling-2-Small-EXL3-2.55bpw): routed experts at 2.55 bits on average, about 188 GiB |
| Engine | [TensorFold](https://github.com/ajensenwaud/TensorFold) with Mia AI Lab's patches, one half of the model on each Spark |
| Recipe | [MiaAI-Lab/Inkling-2-Small-DGX-Sparks](https://github.com/MiaAI-Lab/Inkling-2-Small-DGX-Sparks), pinned to commit `5afbcad` |

**This is not the original model.** The 2.55-bit build is a lossy compression of the official weights, made by Mia AI Lab and not by Thinking Machines, so its answers can differ from the official model's. Thinking Machines' published benchmark scores do not apply to it.

This repo does not contain an engine. `start.sh` fetches Mia AI Lab's recipe at the pinned commit and runs it with settings for a two-Spark setup that needs no NFS export and no `sudo`: each Spark keeps its own copy of the checkpoint. All engine work is theirs; read their README for the full list of settings and credits.

## Results on this setup

Measured on 2026-12-19 on two DGX Sparks (GB10, 128 GB unified memory each) joined by one ConnectX-7 cable:

| | |
|---|---|
| Checkpoint on disk | 192 GB on each Spark |
| Memory in use while serving | about 113 GB on the first Spark, 104 GB on the second |
| Download | about 30 minutes on this connection |
| Time to load the model | 275 s (weights already on both Sparks, engine image already built) |
| Generation speed | 33 to 38 tokens/s on a prose prompt, one request at a time |
| Portfolio agent example | 10 of 10 questions correct, 14 s per question on average |

These figures were taken with `CONTEXT=131072 PARALLEL=2 TF_INKLING2_GLOBAL_POOL_TOKENS=262144`, not the recipe's defaults. With the defaults the start stopped at its memory check: the first Spark had 108 GiB available and needed about 111. The speed is from three requests, timed end to end, so treat it as a rough figure. The upstream recipe reports 40.7 tokens/s for one stream on its own hardware.

## Requirements

- Two NVIDIA DGX Sparks joined by their ConnectX-7 ports, with Docker and the NVIDIA Container Toolkit (both come with DGX OS)
- Key-based SSH from the first Spark to the second: `ssh-copy-id user@second-spark`
- About 240 GB of free disk on the first Spark (checkpoint and engine image) and 230 GB on the second
- Nearly all memory free on both Sparks. Stop other models first
- The `hf` command on the first Spark: `pip install -U huggingface_hub`
- Python 3.9 or later for the example (standard library only)

The checkpoint is public, so no Hugging Face token is needed.

## Quick start

On the Spark that will serve the API:

```bash
git clone https://github.com/janaavula/Inkling-2-Small-2x-DGX-Sparks.git && cd Inkling-2-Small-2x-DGX-Sparks
WORKER=user@192.168.100.11 ./start.sh
```

`WORKER` is the SSH target of the second Spark, on the ConnectX-7 link. Put it in `.env` (see [.env.example](.env.example)) to avoid typing it each time.

`start.sh` fetches the pinned recipe into `upstream/`, downloads the checkpoint, copies it to the second Spark with `rsync`, builds the engine image on first run and waits until the server answers. The server speaks the OpenAI chat API on `http://127.0.0.1:8888/v1`:

```bash
curl http://127.0.0.1:8888/v1/chat/completions -H 'Content-Type: application/json' -d '{
  "model": "Inkling-2-Small",
  "chat_template_kwargs": {"reasoning_effort": "low"},
  "messages": [{"role": "user", "content": "In two sentences, what is a covered call?"}]
}'
```

Stop the server on both Sparks and free their memory with `./stop.sh`.

### Settings

| Variable | Default | Meaning |
|---|---|---|
| `WORKER` | none (required) | SSH target of the second Spark |
| `MASTER_ADDR` | found from the route to `WORKER` | This Spark's address on the link to the worker |
| `PORT` | `8888` | Port on this machine |
| `BIND` | `127.0.0.1` | Address to listen on. `0.0.0.0` opens it to your network, and there is no API key |
| `MODELS` | `~/models/hf` | Folder the checkpoint is kept in on both Sparks. `WORKER_MODELS` sets a different one for the worker |

Every other variable (`CONTEXT`, `PARALLEL`, `DRAFTS`, `VISION`, `REASONING_EFFORT` and so on) is passed to the upstream recipe unchanged. Its defaults are a 524,288-token window per request and four requests at once.

## Example: a private portfolio analyst

Brokerage records are the kind of data people do not want to send to a hosted model. In [examples/portfolio_agent](examples/portfolio_agent) the model answers plain-English questions about a SQLite database of accounts, trades, prices and dividends. It has two tools: `list_tables` to see the schema and `run_sql` to run a read-only query. The database is made up and nothing leaves the two machines. This is a demo of tool calling, not investment advice.

```bash
cd examples/portfolio_agent
python3 make_data.py
python3 agent.py "Which sector is my largest by market value at the latest prices?"
```

The agent prints each tool call, then the model's answer.

### Scored run

`make_data.py` also writes 10 questions whose answers are computed in plain Python, independently of the model's SQL. `--eval` runs them all and checks each answer (numbers must be within 0.5%):

```bash
python3 agent.py --eval
```

The questions cover fees, share counts, market value by sector and account, dividends in a quarter, weighted average cost, position concentration and unrealized gain. This is a small check that the setup works end to end, not a benchmark.

Result at `medium` effort on two Sparks, saved in [results_medium.json](examples/portfolio_agent/results_medium.json), next to Muse Glimmer 1.5 on one Spark ([its results](https://github.com/janaavula/Muse-Glimmer-1.5-DGX-Spark#scored-run)) on the same database and questions:

| | Inkling 2 Small, two Sparks | Muse Glimmer 1.5, one Spark |
|---|---|---|
| Correct | 10 of 10 | 10 of 10 |
| Total time | 141 s (4 to 30 s per question) | 432 s (12 to 66 s per question) |
| Tool calls | 51 | 55 |
| Generated tokens | 6,958 | 8,454 |

Both models answered every question; Inkling 2 Small was about three times faster, on twice the hardware and with a build quantized to 2.55 bits. Each model was run once on 10 questions, so this does not rank them on quality.

The database is opened read-only, so a statement that tries to change it fails in SQLite. Keep that pattern if you point the agent at real data, and add a confirmation step before any tool that can change something.

## Differences from the Muse Glimmer example

- The reasoning effort goes in `chat_template_kwargs.reasoning_effort`, and the choices are `none`, `minimal`, `low`, `medium`, `high`, `xhigh` and `max`.
- The agent sends no sampling settings, so the server's defaults apply (temperature 1.0).
- The model name is `Inkling-2-Small` and the port is `8888`.

## Troubleshooting

- **`Cannot reach ... over SSH without a password`**: run `ssh-copy-id` for the worker, then try `ssh user@worker true`.
- **The start stops at a memory check** (`has only 108 GiB MemAvailable; needs ~111 GiB`): run `free -g` on both Sparks and stop other models. If it is still short, use a smaller pool: `CONTEXT=131072 PARALLEL=2 TF_INKLING2_GLOBAL_POOL_TOKENS=262144 ./start.sh`.
- **Logs**: `docker logs -f inkling2-small-tf` on the first Spark.

## License

The scripts in this repo are under the [MIT license](LICENSE). The upstream recipe is Apache 2.0 and is fetched at run time, not copied here. Inkling 2 Small is released by Thinking Machines under Apache 2.0; see its [model card](https://huggingface.co/thinkingmachines/Inkling-2-Small). This repo is not affiliated with Thinking Machines, Mia AI Lab or Meta.
