SHELL := /bin/bash
PYINFRA := uv run pyinfra inventory.py
KEY := .secrets/id_ed25519
# Read from inventory.py so the VM list lives in one place; control plane first
VMS = $(shell uv run python -c 'import inventory; print(*[name for name, _ in inventory.k8s])')
CONFIRM = @read -rp "$(1) Type yes: " answer && [ "$$answer" = yes ]

.PHONY: help vms cluster addons up start stop check snapshot restore destroy lint leaks test hooks

help:       ## show this list
	@grep -E '^[a-z]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:[^#]*## /\t/' | expand -t 12

$(KEY):
	mkdir -p -m 700 .secrets
	ssh-keygen -q -t ed25519 -N '' -C k8s-lab -f $@

vms: $(KEY) ## create empty VMs, to practise kubeadm by hand
	$(PYINFRA) playbooks/vms.py --limit hypervisor -y

cluster:    ## install Kubernetes on the VMs
	$(PYINFRA) playbooks/cluster.py --limit k8s -y

addons:     ## connect kubectl and install the add-ons
	$(PYINFRA) playbooks/addons.py --limit hypervisor -y

up:         ## vms + cluster + addons
	$(MAKE) vms
	$(MAKE) cluster
	$(MAKE) addons

start:      ## start the VMs and wait until the cluster has recovered
	booted=$$(date +%s) && incus start $(VMS) && scripts/wait-ready.sh $$booted

stop:       ## shut the VMs down cleanly
	incus stop $(VMS)

check:      ## test nodes, DNS, pod network and NetworkPolicy
	scripts/check.sh

snapshot:   ## NAME=x: save the whole cluster (VMs must be stopped)
	@[ -n "$(NAME)" ] || { echo "usage: make snapshot NAME=x"; exit 1; }
	@! incus list -f csv -c s | grep -q RUNNING || { echo "run make stop first"; exit 1; }
	for vm in $(VMS); do incus snapshot create $$vm "$(NAME)" || exit 1; done

restore:    ## NAME=x: go back to a snapshot (VMs must be stopped)
	@[ -n "$(NAME)" ] || { echo "usage: make restore NAME=x"; exit 1; }
	@! incus list -f csv -c s | grep -q RUNNING || { echo "run make stop first"; exit 1; }
	@for vm in $(VMS); do incus snapshot show $$vm "$(NAME)" >/dev/null || exit 1; done
	$(call CONFIRM,Changes made after $(NAME) will be lost.)
	for vm in $(VMS); do incus snapshot restore $$vm "$(NAME)" || exit 1; done

destroy:    ## delete the VMs and their snapshots
	$(call CONFIRM,This deletes $(VMS) and all their snapshots.)
	incus delete --force $(VMS)

lint:       ## check code style with ruff
	uv run ruff check . && uv run ruff format --check .

leaks:      ## scan the git history for leaked secrets
	uv run betterleaks git . --redact

test:       ## run the unit tests
	uv run pytest -q

hooks:      ## run ruff and betterleaks before every commit (once per clone)
	git config core.hooksPath .githooks
