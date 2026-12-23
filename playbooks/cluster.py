"""Turn the VMs into a cluster. Limit: k8s."""

from pyinfra import host

from roles.base.tasks import base
from roles.containerd.tasks import containerd
from roles.control_plane.tasks import control_plane
from roles.kube_packages.tasks import kube_packages
from roles.worker.tasks import worker

base()
containerd()
kube_packages()

if "control_plane" in host.groups:
    control_plane()
if "workers" in host.groups:
    worker()
