# k8s-lab

A three-node Kubernetes cluster for CKA practice, running in Incus VMs on one laptop. Built with kubeadm, automated with pyinfra.

![The cluster](docs/images/cluster.svg)

## Daily use

```bash
make start                       # about 1.5 minutes
make stop                        # returns all the RAM
make check                       # test nodes, DNS, Pod network, NetworkPolicy
ssh cp1                          # also w1, w2
```

Go back to the clean cluster. Everything done after the snapshot is lost:

```bash
make stop
make restore NAME=clean-1.37     # or clean-1.36, to practise the upgrade
make start
```

`make help` lists every command.

## Documentation

| Read | When |
|---|---|
| [docs/README.md](docs/README.md) | You want to build the cluster by hand, with plain Linux commands |
| [RUNBOOK.md](RUNBOOK.md) | You want the design, the pyinfra build, CKA exercises, troubleshooting or removal |

## Build with pyinfra

On a new machine, after installing Incus and `uv`:

```bash
uv sync
sudo bash scripts/host-prep.sh   # once: firewall rules
make up                          # VMs, Kubernetes, add-ons
make check
```

## Work on the code

Run this once per clone:

```bash
uv sync
make hooks
```

Every `git commit` then runs two checks, and stops if one fails:

| Check | Finds | Run it yourself |
|---|---|---|
| [ruff](https://docs.astral.sh/ruff/) | Python errors and wrong formatting | `make lint` |
| [betterleaks](https://github.com/betterleaks/betterleaks) | Keys, tokens and passwords | `make leaks` (scans the git history) |

- Fix formatting with `uv run ruff format .`, then `git add` the files again.
- If betterleaks is wrong about a line, add the comment `betterleaks:allow` to that line. Do not use `--no-verify`.
- `make test` runs the unit tests. The hook does not run them.
- Every push to `main` runs all three (`make leaks`, `make lint`, `make test`) on [GitHub Actions](.github/workflows/ci.yml).
- `.secrets/` holds the lab's SSH key. Git ignores it. Never commit it.
