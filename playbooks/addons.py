"""Connect kubectl and install the add-ons. Limit: hypervisor."""

from roles.addons.tasks import addons
from roles.kubeconfig.tasks import kubeconfig

kubeconfig()
addons()
