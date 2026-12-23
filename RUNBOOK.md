# Runbook: cụm Kubernetes trên Incus để luyện CKA

Tài liệu này đủ để một người hoặc một agent khác dựng cụm từ đầu, bật/tắt, làm hỏng rồi khôi phục, và gỡ sạch.

> **Trạng thái (23/12/2026):** cụm đã dựng và chạy tốt trên 3 VM. Đã thử thật: dựng từ đầu, chạy lại không đổi gì, tắt/bật, chụp/khôi phục snapshot, DNS, NetworkPolicy, PVC, Ingress, Gateway API. **Chưa thử:** khởi động lại máy chủ, các bài luyện ở mục 7, gỡ sạch ở mục 9.

> **Muốn tự gõ tay từ con số 0?** Xem [docs/README.md](docs/README.md): 7 bài hướng dẫn bằng tiếng Anh, chỉ dùng lệnh Linux, có giải thích về mount, mạng và quyền kubeconfig.

## Mục lục
1. [Quy tắc bắt buộc](#1-quy-tắc-bắt-buộc)
2. [Kiến trúc](#2-kiến-trúc)
3. [Thông số chốt](#3-thông-số-chốt)
4. [Trình tự và cấu trúc project](#4-trình-tự-và-cấu-trúc-project)
5. [Các bước dựng cụm](#5-các-bước-dựng-cụm)
6. [Dùng hằng ngày](#6-dùng-hằng-ngày)
7. [Bài luyện CKA](#7-bài-luyện-cka)
8. [Xử lý sự cố](#8-xử-lý-sự-cố)
9. [Gỡ sạch](#9-gỡ-sạch)
10. [Bảng tiến độ](#10-bảng-tiến-độ)

## 1. Quy tắc bắt buộc

Dành cho mọi agent làm theo tài liệu này:

1. **Xin phép trước khi xoá VM, khôi phục snapshot hoặc dựng lại từ đầu.** Cụm đang có thể chứa bài làm của chủ máy.
2. **Làm đúng thứ tự.** Mỗi giai đoạn có mục "Đạt khi"; chưa đạt thì dừng và báo, không làm tiếp.
3. **Không tự chạy `sudo` trên máy chủ.** Gom lệnh thành một khối, đưa chủ máy tự chạy. `sudo` *bên trong VM* thì được.
4. **Ổ của VM phải nằm trên `/home`**, không để trên `/` (chỉ còn khoảng 9 GB).
5. **VM không tự chạy khi mở máy:** luôn giữ `boot.autostart=false`.
6. **Chỉ có một cụm.** Không dựng lại kind.
7. **Không đụng tới:** phân vùng NTFS (Windows), context `admin@cka` trong `~/.kube/config`, mã nguồn `~/kobecloud` và `~/devsecops`.
8. **Không đổi phiên bản ở mục 3** nếu chưa kiểm tra tương thích và chưa ghi lại lý do.
9. **Không commit bí mật:** `.secrets/` (SSH key, kubeconfig) phải nằm trong `.gitignore`.
10. Chạy các khối lệnh bằng `bash`, không dán thẳng vào `zsh`: máy này có alias dễ gây nhầm (`sleep` là lệnh ngủ máy, `k` đã bị gán).

## 2. Kiến trúc

![Kiến trúc cụm](docs/images/kien-truc.svg)

### Từng thành phần làm gì

| Thành phần | Vai trò | Vì sao chọn |
|---|---|---|
| Incus | Tạo và quản lý VM | Đã cài sẵn, có snapshot |
| VM (không phải container) | Mỗi node là một máy Linux thật | Luyện được kubelet, systemd, kernel, SSH như đề thi |
| pyinfra + uv | Tự động hoá bằng Python | Code đọc được, chạy lại nhiều lần an toàn |
| kubeadm | Cài và nâng cấp cụm | Có trong đề cương CKA |
| containerd | Chạy container | Lấy từ kho Docker để có bản 2.x; bản trong kho Ubuntu 24.04 là 1.6, quá cũ |
| Calico | Mạng Pod | Hỗ trợ NetworkPolicy |

### Mạng

- `k8sbr0` là switch ảo của riêng cụm. Máy bạn là `10.20.0.1`, các VM ra Internet qua NAT.
- Từ máy bạn gọi thẳng được IP của VM. Máy khác trong Wi-Fi không thấy cụm.
- Tên `k8s-api` trỏ về `cp1`. `kubeadm init` dùng tên này thay cho IP, nhờ vậy sau này mới thêm được `cp2`, `cp3`.

### Lưu trữ

![Lưu trữ](docs/images/luu-tru.svg)

- Incus luôn đặt file pool trong `/var/lib/incus/disks`, tức là trên `/`.
- Ta **bind mount** thư mục `/home/incus-disks` vào đúng chỗ đó. Incus vẫn ghi vào đường dẫn cũ, nhưng dữ liệu thật nằm trên `/home`.
- Một dòng trong `/etc/fstab` làm việc này tự động mỗi lần mở máy. Mount không tốn RAM hay CPU đáng kể.
- Bên trong là **LVM thin pool**: snapshot nhanh và chỉ tốn chỗ cho phần thay đổi.

> **Vì sao không dùng btrfs?** Tài liệu Incus ghi không nên dùng pool btrfs cho VM: ổ của VM là một file lớn bị ghi ngẫu nhiên, nên có thể chạm quota dù chưa đầy. LVM cấp thẳng block device cho VM nên tránh được chuyện này.

## 3. Thông số chốt

### Máy ảo

| VM | IP | vCPU | RAM | Ổ tối đa | Khi nào chạy |
|---|---|---|---|---|---|
| `cp1` | 10.20.0.10 | 2 | 2560 MiB | 15 GiB | luôn có |
| `w1` | 10.20.0.11 | 2 | 1536 MiB | 15 GiB | luôn có |
| `w2` | 10.20.0.12 | 2 | 1536 MiB | 15 GiB | luôn có |
| `cp2`, `cp3` | 10.20.0.13, .14 | 2 | 2560 MiB | 15 GiB | chỉ khi luyện HA |

Tổng khi bật 3 VM: tối đa 5.5 GiB RAM (lúc rảnh, `kubectl top` đo được khoảng 2.8 GiB). Khi tắt: 0 RAM, 0 CPU.

### Mạng

| Dải | Dùng cho |
|---|---|
| 10.20.0.0/24 | VM |
| 10.20.0.50 - 10.20.0.150 | DHCP của Incus |
| 10.20.0.200 - 10.20.0.220 | MetalLB (Service kiểu LoadBalancer) |
| 10.244.0.0/16 | Pod |
| 10.96.0.0/12 | Service (mặc định của kubeadm) |

### Phiên bản

Nơi khai báo thật là `group_data/all.py`; đổi ở đó thì sửa luôn bảng này.

| Phần mềm | Phiên bản | Ghi chú |
|---|---|---|
| Ubuntu (VM) | 24.04, `images:ubuntu/noble/cloud` | |
| Kubernetes lúc cài | 1.36.8 (gói `1.36.8-1.1`) | Cố ý thấp hơn đề thi một bản |
| Kubernetes sau nâng cấp | 1.37.4 (gói `1.37.4-1.1`) | Đề thi CKA đang dùng 1.37 |
| containerd.io | 2.4.x, kho Docker | |
| Calico | v3.33.1 | Đã test với k8s 1.35 đến 1.37 |
| local-path-provisioner | v0.0.39 | StorageClass mặc định |
| metrics-server | v0.9.2 | Cho `kubectl top` và HPA |
| MetalLB | v0.16.2 | |
| Gateway API CRD | v1.7.1 | Traefik v3.8.2 được build với bản 1.7 |
| Traefik (chart) | 43.3.1 | Một phần mềm lo cả Ingress và Gateway API |
| pyinfra | 3.11.3 | |

## 4. Trình tự và cấu trúc project

![Trình tự dựng cụm](docs/images/trinh-tu.svg)

### Cây thư mục

```
~/kubernetes/
├── inventory.py                 máy nào, IP nào, thuộc nhóm nào
├── group_data/                  biến theo nhóm
│   ├── all.py                     phiên bản, mạng, addon
│   ├── hypervisor.py              pool, image, cấu hình VM
│   └── k8s.py                     cách SSH vào VM
├── playbooks/                   điểm chạy, chỉ gọi role
│   ├── vms.py                     GĐ 2
│   ├── cluster.py                 GĐ 3, 4 và join worker
│   └── addons.py                  kubeconfig và GĐ 6
├── roles/                       mỗi thư mục lo một việc
│   ├── incus_host/tasks.py        pool, mạng, profile, VM
│   ├── base/tasks.py              hosts, swap, module, sysctl
│   ├── containerd/                tasks.py, files/config.toml
│   ├── kube_packages/tasks.py     kubelet, kubeadm, kubectl
│   ├── control_plane/tasks.py     kubeadm init, Calico
│   ├── worker/tasks.py            kubeadm join
│   ├── kubeconfig/                tasks.py, files/merge.sh
│   └── addons/                    tasks.py, files/metallb-pool.yaml
├── library/                     hàm dùng lại giữa các role
│   ├── incus.py                   đọc trạng thái và tạo/sửa object Incus
│   ├── apt_source.py              thêm kho APT có chữ ký
│   └── kube.py                    ensure(): chỉ chạy khi cụm còn thiếu
├── scripts/
│   ├── host-prep.sh               GĐ 1, cần sudo
│   ├── wait-ready.sh              chờ cụm hồi phục, `make start` gọi
│   └── check.sh                   GĐ 7
├── tests/test_project.py        kiểm tra IP, phiên bản, hàm so sánh
├── docs/                        hướng dẫn dựng tay (tiếng Anh) và hình
├── .githooks/pre-commit         ruff và betterleaks trước mỗi commit
├── Makefile                     lệnh ngắn cho mọi việc
├── pyproject.toml, uv.lock      thư viện và phiên bản khoá
└── .secrets/                    SSH key, known_hosts (không commit)
```

### Đối chiếu với Ansible

| Ansible | Project này |
|---|---|
| `inventory/hosts` | `inventory.py` |
| `[k8s:children]` | `k8s = control_plane + workers` |
| `group_vars/` | `group_data/` |
| `playbooks/*.yml` | `playbooks/*.py` |
| `roles/x/tasks/main.yml` | `roles/x/tasks.py` |
| `roles/x/files/` | `roles/x/files/` |
| `library/` (module tự viết) | `library/` |
| `site.yml` | `make up` |
| handler / `notify` | `_if=<thao tác>.did_change` |
| `when:` | `if` của Python, dựa trên `host.get_fact(...)` |
| `--check` | `--dry` |
| `--limit` | `--limit` |

### Nhóm máy

| Nhóm | Gồm | Dùng cho |
|---|---|---|
| `hypervisor` | `@local` (máy bạn) | Incus, kubectl, helm |
| `control_plane` | `cp1` | `kubeadm init` |
| `workers` | `w1`, `w2` | `kubeadm join` |
| `k8s` | `control_plane` + `workers` | Phần chung của mọi node |

Playbook phải chạy kèm `--limit`, vì lúc tạo VM thì chưa có gì để SSH vào. `Makefile` đã làm sẵn việc này.

### Thư viện

| Gói | Để làm gì |
|---|---|
| `pyinfra` | Tự động hoá |
| `ruff` (dev) | Kiểm tra và định dạng code |
| `pytest` (dev) | Chạy test |
| `betterleaks-cli` (dev) | Tìm key, token, mật khẩu lọt vào git |

Trên máy mới chỉ cần `uv sync`, rồi `make hooks`.

### Makefile

| Lệnh | Việc |
|---|---|
| `make help` | Liệt kê các lệnh |
| `make vms` | GĐ 2: chỉ tạo VM trống để tự gõ kubeadm |
| `make cluster` | GĐ 3 đến 5: cài Kubernetes |
| `make addons` | Nối kubectl và GĐ 6 |
| `make up` | Cả ba lệnh trên |
| `make start` / `make stop` | Bật / tắt cụm |
| `make check` | GĐ 7 |
| `make snapshot NAME=x` / `make restore NAME=x` | Chụp / khôi phục cả cụm, khi đã `make stop` |
| `make destroy` | Xoá VM và snapshot, có hỏi xác nhận |
| `make lint` / `make test` | Kiểm tra code |
| `make leaks` | Quét lịch sử git tìm bí mật bị lộ |
| `make hooks` | Bật kiểm tra tự động trước mỗi commit (một lần cho mỗi bản clone) |

### Quy ước khi sửa code

- **Thêm VM worker:** thêm một dòng vào `workers` trong `inventory.py`, chạy `make vms cluster`.
- **Thêm role:** tạo `roles/<tên>/tasks.py` có một hàm gắn `@deploy("...")`, rồi gọi hàm đó trong playbook.
- **Biến** đặt ở `group_data/`, không ghi cứng trong role.
- **Chỉ đưa vào `library/`** thứ có từ hai role dùng, hoặc là module cho một công cụ như Incus.
- **Chạy lại phải an toàn:** đọc trạng thái trước, chỉ thay đổi khi còn thiếu.
- Trước khi commit: `make lint test`. Hook tự chạy ruff và betterleaks; có lỗi thì commit bị chặn.
- Không dùng `git commit --no-verify` để bỏ qua betterleaks. Nếu nó báo nhầm, thêm chú thích `betterleaks:allow` ở đúng dòng đó.

## 5. Các bước dựng cụm

**Đường nhanh:** GĐ 0, GĐ 1, rồi `make up`, rồi `make check`.

Các lệnh bên dưới là bản gõ tay của những việc role làm, dùng để hiểu, để luyện thi và để tìm lỗi. Đừng trộn hai cách trên cùng một node khi đang làm dở.

### GĐ 0: Kiểm tra máy

```bash
free -h                      # available nên từ 7 GiB
df -h / /home                # / còn ít nhất 3 GB, /home còn ít nhất 50 GB
ls -l /dev/kvm               # phải tồn tại
id -nG | grep -w incus-admin # user có quyền dùng Incus
incus storage list           # phải trống
incus list                   # phải trống
command -v lvm thin_check    # phải có cả hai
ip route | grep 10.20.0 || echo "dải mạng còn trống"
```

**Đạt khi:** mọi dòng đúng như ghi chú. Nếu Incus đã có pool hoặc VM, dừng lại và hỏi chủ máy.

### GĐ 1: Chuẩn bị host (sudo, chỉ một lần)

Chủ máy tự chạy trong terminal:

```bash
sudo bash ~/kubernetes/scripts/host-prep.sh
```

Script dừng lại nếu Incus đã có dữ liệu, và không làm gì nếu đã chạy rồi. Nó sao lưu `/etc/fstab`, thêm một dòng bind mount, mount ngay, rồi mở `ufw`:

| Phần | Giải thích |
|---|---|
| `bind` | Cho một thư mục hiện ra ở đường dẫn thứ hai |
| `nofail` | Mount lỗi thì máy vẫn khởi động bình thường |
| `x-systemd.before=incus.service` | Mount xong rồi Incus mới chạy |
| Ba dòng `ufw` | `ufw` đang bật nên mặc định chặn VM. Chỉ mở DHCP, DNS và đường ra ngoài |

**Đạt khi:** dòng cuối in ra `/var/lib/incus/disks` với nguồn trỏ tới `/home` (dạng `/dev/nvme0n1p8[/incus-disks]`).

### GĐ 2: Pool, mạng và VM

**2.1 Pool và mạng**
```bash
incus storage create k8s lvm size=50GiB
incus network create k8sbr0 \
  ipv4.address=10.20.0.1/24 ipv4.nat=true ipv6.address=none \
  ipv4.dhcp.ranges=10.20.0.50-10.20.0.150
```

**2.2 SSH key riêng**
```bash
cd ~/kubernetes
mkdir -p -m 700 .secrets
grep -qx '.secrets/' .gitignore 2>/dev/null || echo '.secrets/' >> .gitignore
[ -f .secrets/id_ed25519 ] || ssh-keygen -t ed25519 -N '' -C k8s-lab -f .secrets/id_ed25519
```

**2.3 Profile chung**
```bash
incus profile create k8s
incus profile device add k8s root disk path=/ pool=k8s size=15GiB
incus profile device add k8s eth0 nic network=k8sbr0 name=eth0
incus profile set k8s limits.cpu=2 boot.autostart=false
incus profile set k8s cloud-init.user-data - <<EOF
#cloud-config
ssh_authorized_keys:
  - $(cat .secrets/id_ed25519.pub)
package_update: true
packages: [openssh-server]
EOF
```
Cloud-init cài SSH và thêm key cho user `ubuntu` ở lần khởi động đầu.

**2.4 Tạo VM**
```bash
while read -r name ip mem; do
  incus init images:ubuntu/noble/cloud "$name" --vm -p k8s \
    -c limits.memory="$mem" -d eth0,ipv4.address="$ip" </dev/null
  incus start "$name"
done <<'EOF'
cp1 10.20.0.10 2560MiB
w1 10.20.0.11 1536MiB
w2 10.20.0.12 1536MiB
EOF
```

**2.5 Chờ và kiểm tra** (VM cần khoảng một phút để `incus exec` dùng được)
```bash
for n in cp1 w1 w2; do incus exec "$n" -- cloud-init status --wait; done
incus list
for i in 10 11 12; do
  ssh -i .secrets/id_ed25519 -o IdentitiesOnly=yes -o UserKnownHostsFile=.secrets/known_hosts \
      -o StrictHostKeyChecking=accept-new ubuntu@10.20.0.$i 'hostname; curl -sI https://pkgs.k8s.io | head -1'
done
```

**Đạt khi:** 3 VM `RUNNING` đúng IP, SSH vào được, mỗi VM nhận được phản hồi HTTP từ Internet.

> `make vms` làm đúng GĐ 2 rồi dừng. Role: `incus_host`.

### GĐ 3: Chuẩn bị mọi node

Role: `base`, `containerd`, `kube_packages`.

Chạy **trong từng VM** (`cp1`, `w1`, `w2`), sau khi `sudo -i`:

```bash
set -euo pipefail

# Tên API dùng chung
grep -q k8s-api /etc/hosts || echo '10.20.0.10 k8s-api' >> /etc/hosts

# Swap phải tắt
swapoff -a
sed -i '/\sswap\s/s/^#*/#/' /etc/fstab

# Module và sysctl cho mạng Pod
printf 'overlay\nbr_netfilter\n' > /etc/modules-load.d/k8s.conf
modprobe overlay; modprobe br_netfilter
cat > /etc/sysctl.d/k8s.conf <<'EOF'
net.bridge.bridge-nf-call-iptables = 1
net.bridge.bridge-nf-call-ip6tables = 1
net.ipv4.ip_forward = 1
EOF
sysctl --system >/dev/null

# Kho gói
apt-get update
apt-get install -y ca-certificates curl gpg
install -d -m 755 /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
curl -fsSL https://pkgs.k8s.io/core:/stable:/v1.36/deb/Release.key | gpg --dearmor --yes -o /etc/apt/keyrings/kubernetes.gpg
chmod a+r /etc/apt/keyrings/*
echo 'deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu noble stable' > /etc/apt/sources.list.d/docker.list
echo 'deb [signed-by=/etc/apt/keyrings/kubernetes.gpg] https://pkgs.k8s.io/core:/stable:/v1.36/deb/ /' > /etc/apt/sources.list.d/kubernetes.list
apt-get update

# containerd
apt-get install -y containerd.io
containerd config default > /etc/containerd/config.toml
sed -i 's/SystemdCgroup = false/SystemdCgroup = true/' /etc/containerd/config.toml
grep -q 'SystemdCgroup = true' /etc/containerd/config.toml
systemctl enable containerd
systemctl restart containerd

# kubeadm, kubelet, kubectl; khoá phiên bản
apt-get install -y kubelet=1.36.8-1.1 kubeadm=1.36.8-1.1 kubectl=1.36.8-1.1
apt-mark hold kubelet kubeadm kubectl
systemctl enable kubelet
```

| Việc | Vì sao |
|---|---|
| Tắt swap | Mặc định kubelet từ chối chạy khi có swap |
| `br_netfilter`, `ip_forward` | Để gói tin giữa các Pod đi qua iptables và được chuyển tiếp |
| `SystemdCgroup = true` | kubelet và containerd phải dùng chung cách quản lý tài nguyên |
| Ghi lại `config.toml` | Bản đi kèm gói Docker tắt CRI, kubelet sẽ không kết nối được |
| `apt-mark hold` | Tránh `apt upgrade` vô tình nâng cụm |

**Đạt khi:** `containerd --version` là 2.x và `kubeadm version -o short` in `v1.36.8` trên cả 3 VM. kubelet khởi động lại liên tục lúc này là bình thường, vì chưa có cụm.

### GĐ 4: Tạo control plane

Role: `control_plane`.

**4.1 Trên `cp1`** (root)
```bash
kubeadm init \
  --kubernetes-version v1.36.8 \
  --control-plane-endpoint k8s-api:6443 \
  --apiserver-advertise-address 10.20.0.10 \
  --pod-network-cidr 10.244.0.0/16
```

**4.2 Cho user `ubuntu` trên `cp1` dùng `kubectl`**
```bash
mkdir -p /home/ubuntu/.kube
cp /etc/kubernetes/admin.conf /home/ubuntu/.kube/config
chown -R ubuntu:ubuntu /home/ubuntu/.kube
```

**4.3 Calico**
```bash
export KUBECONFIG=/etc/kubernetes/admin.conf
kubectl apply -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/calico.yaml
kubectl -n kube-system rollout status ds/calico-node --timeout=300s
kubectl get nodes
```
Không cần sửa dải IP trong file Calico: nó tự đọc từ cấu hình kubeadm.

**Đạt khi:** `cp1` là `Ready`, hai pod `coredns` là `Running`.

### GĐ 5: Thêm worker và nối `kubectl` trên máy

Role: `worker`, `kubeconfig`.

**5.1 Lấy lệnh join trên `cp1`**
```bash
kubeadm token create --print-join-command
```

**5.2 Chạy lệnh vừa in ra trên `w1` và `w2`** (root). Token hết hạn sau 24 giờ; hết hạn thì chạy lại 5.1.

**5.3 Thêm context vào máy chủ**
```bash
cd ~/kubernetes
umask 077
incus exec cp1 -- cat /etc/kubernetes/admin.conf |
  sed -e 's/kubernetes-admin@kubernetes/incus-k8s/g' \
      -e 's/kubernetes-admin/incus-k8s-admin/g' \
      -e 's/name: kubernetes$/name: incus-k8s/' \
      -e 's/cluster: kubernetes$/cluster: incus-k8s/' \
      -e 's#https://k8s-api:6443#https://10.20.0.10:6443#' > .secrets/kubeconfig

cp -a ~/.kube/config ~/.kube/config.bak.$(date +%Y%m%d%H%M%S)
# File mới đứng trước để ghi đè mục incus-k8s cũ nếu cụm được dựng lại
KUBECONFIG=.secrets/kubeconfig:$HOME/.kube/config kubectl config view --flatten > .secrets/merged
install -m 600 .secrets/merged ~/.kube/config && rm .secrets/merged
kubectl config use-context incus-k8s
kubectl config get-contexts
```

**Đạt khi:** từ máy chủ, `kubectl get nodes` thấy 3 node `Ready`, và `admin@cka` vẫn còn trong danh sách context.

### GĐ 6: Addon

Role: `addons`.

Chạy từ máy chủ, context `incus-k8s`.

**6.1 StorageClass mặc định**
```bash
kubectl apply -f https://raw.githubusercontent.com/rancher/local-path-provisioner/v0.0.39/deploy/local-path-storage.yaml
kubectl annotate sc local-path storageclass.kubernetes.io/is-default-class=true --overwrite
```

**6.2 metrics-server**
```bash
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.9.2/components.yaml
kubectl -n kube-system get deploy metrics-server -o yaml | grep -q kubelet-insecure-tls ||
kubectl -n kube-system patch deploy metrics-server --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
```
Cờ `--kubelet-insecure-tls` chỉ dùng cho lab, vì chứng chỉ kubelet do kubeadm tạo là tự ký.

**6.3 MetalLB**
```bash
kubectl apply -f https://raw.githubusercontent.com/metallb/metallb/v0.16.2/config/manifests/metallb-native.yaml
kubectl -n metallb-system rollout status deploy/controller --timeout=180s
kubectl apply -f - <<'EOF'
apiVersion: metallb.io/v1beta1
kind: IPAddressPool
metadata: {name: lab, namespace: metallb-system}
spec:
  addresses: [10.20.0.200-10.20.0.220]
---
apiVersion: metallb.io/v1beta1
kind: L2Advertisement
metadata: {name: lab, namespace: metallb-system}
spec:
  ipAddressPools: [lab]
EOF
```
Nếu lệnh cuối báo lỗi webhook, đợi một phút rồi chạy lại.

**6.4 Gateway API và Traefik**
```bash
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.1/standard-install.yaml
helm upgrade --install traefik traefik --repo https://traefik.github.io/charts --version 43.3.1 \
  -n traefik --create-namespace --set providers.kubernetesGateway.enabled=true --wait
```

**Đạt khi:**
```bash
kubectl get sc                    # local-path (default)
kubectl top nodes                 # có số liệu, có thể chờ 1-2 phút
kubectl -n traefik get svc        # EXTERNAL-IP trong dải 10.20.0.200-220
kubectl get gatewayclass          # ACCEPTED = True
```

### GĐ 7: Nghiệm thu

`make check` làm các kiểm tra dưới đây và báo `OK` hoặc `FAIL`.

```bash
kubectl get nodes -o wide
kubectl get pods -A | grep -vE 'Running|Completed'    # chỉ còn dòng tiêu đề

kubectl create ns smoke
kubectl -n smoke create deploy web --image=nginx --replicas=4
kubectl -n smoke expose deploy web --port=80
kubectl -n smoke rollout status deploy/web --timeout=180s
kubectl -n smoke get pods -o wide                     # pod nằm trên cả w1 và w2

# DNS và mạng giữa các node: phải in "ok"
kubectl -n smoke run t1 --rm -i --restart=Never --image=busybox -- \
  sh -c 'for i in 1 2 3 4 5 6 7 8; do wget -qO- -T 3 http://web >/dev/null || exit 1; done; echo ok'

# NetworkPolicy: chặn hết rồi thử lại, lần này phải in "bi chan"
kubectl -n smoke apply -f - <<'EOF'
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: deny-all}
spec: {podSelector: {matchLabels: {app: web}}, policyTypes: [Ingress]}
EOF
kubectl -n smoke run t2 --rm -i --restart=Never --image=busybox -- \
  sh -c 'wget -qO- -T 3 http://web >/dev/null && echo "LOI: khong chan" || echo "bi chan"'

kubectl delete ns smoke
```

Sau đó thử bật/tắt và chụp trạng thái sạch:
```bash
incus stop w1 w2 cp1
for n in cp1 w1 w2; do incus snapshot create "$n" clean-1.36; done
incus start cp1 w1 w2
kubectl wait --for=condition=Ready node --all --timeout=300s
```

**Đạt khi:**
- Mọi kiểm tra trên đúng, và cụm tự hồi phục sau khi bật lại.
- `make up` lần hai không thay đổi gì.
- Khởi động lại máy chủ một lần: `findmnt /var/lib/incus/disks` vẫn trỏ về `/home`, `incus list` cho thấy các VM vẫn `STOPPED`.

## 6. Dùng hằng ngày

| Muốn | Lệnh |
|---|---|
| Bật cụm và chờ sẵn sàng | `make start` |
| Vào một node | `incus exec cp1 -- bash` hoặc SSH user `ubuntu` |
| Tắt cụm | `make stop` |
| Xem RAM, IP | `incus list` |
| Xem chỗ đã dùng | `incus storage info k8s` |

- **Tắt khi không dùng thì không ảnh hưởng máy:** không tốn RAM hay CPU, chỉ còn chiếm ổ cứng.
- `make start` mất khoảng 1.5 phút, `make stop` khoảng 10 giây.
- Ngay sau khi bật, pod hiện `Unknown`, `Error` hoặc `CrashLoopBackOff` trong khoảng một phút là bình thường. `make start` tự chờ qua lúc này; nếu bật bằng `incus start` thì phải tự chờ.
- Tắt đúng lệnh rồi hãy tắt máy. Tránh `incus stop --force`, vì có thể làm hỏng etcd.
- Chứng chỉ của kubeadm hết hạn sau 1 năm. Nâng cấp cụm sẽ tự gia hạn; hoặc chạy `kubeadm certs renew all` trên `cp1` rồi khởi động lại `cp1`.

### Snapshot và khôi phục

Luôn chụp và khôi phục **cả 3 VM cùng lúc, khi đã tắt**. Nếu chỉ khôi phục một node, trạng thái cụm sẽ lệch nhau.

```bash
# Chụp
make stop && make snapshot NAME=clean-1.36 && make start

# Khôi phục (mất mọi thay đổi sau lúc chụp)
make stop && make restore NAME=clean-1.36 && make start

# Xoá snapshot cũ để lấy lại chỗ
for n in cp1 w1 w2; do incus snapshot delete "$n" clean-1.36; done
```

## 7. Bài luyện CKA

Chụp snapshot trước mỗi bài, làm xong thì khôi phục.

### Bài 1: Tự dựng cụm
Tạo VM trống bằng GĐ 2, rồi tự gõ GĐ 3 đến GĐ 5, chỉ mở tài liệu kubernetes.io.

### Bài 2: Nâng cấp 1.36 lên 1.37

Trên `cp1` (root):
```bash
curl -fsSL https://pkgs.k8s.io/core:/stable:/v1.37/deb/Release.key | gpg --dearmor --yes -o /etc/apt/keyrings/kubernetes.gpg
sed -i 's#/v1.36/#/v1.37/#' /etc/apt/sources.list.d/kubernetes.list
apt-get update
apt-mark unhold kubeadm && apt-get install -y kubeadm=1.37.4-1.1 && apt-mark hold kubeadm
kubeadm upgrade plan
kubeadm upgrade apply v1.37.4
kubectl --kubeconfig /etc/kubernetes/admin.conf drain cp1 --ignore-daemonsets
apt-mark unhold kubelet kubectl && apt-get install -y kubelet=1.37.4-1.1 kubectl=1.37.4-1.1 && apt-mark hold kubelet kubectl
systemctl daemon-reload && systemctl restart kubelet
kubectl --kubeconfig /etc/kubernetes/admin.conf uncordon cp1
```

Sau đó lần lượt `w1`, rồi `w2`:
1. Trên worker: đổi kho gói và nâng `kubeadm` như trên, rồi chạy `kubeadm upgrade node`.
2. Từ máy chủ: `kubectl drain w1 --ignore-daemonsets --delete-emptydir-data`.
3. Trên worker: nâng `kubelet`, `kubectl`, rồi khởi động lại kubelet.
4. Từ máy chủ: `kubectl uncordon w1`.

`kubectl get nodes` phải hiện v1.37.4 ở cả 3 node. Sửa `kube_minor`, `kube_version` trong `group_data/all.py` cho khớp, nếu không `make cluster` sẽ đòi cài lại bản cũ. Chụp snapshot `clean-1.37` và dùng bản này để luyện tiếp.

### Bài 3: Control plane nhiều node (HA)

Làm tay: role `control_plane` chỉ hỗ trợ một node, đừng thêm `cp2`, `cp3` vào `inventory.py`.

1. Tắt worker để đủ RAM: `incus stop w1 w2`. Ba control plane cần khoảng 7.5 GiB.
2. Tạo `cp2` (10.20.0.13) và `cp3` (10.20.0.14) như bước 2.4, mỗi VM 2560 MiB; làm GĐ 3 cho cả hai, dùng đúng phiên bản cụm đang chạy.
3. Trên `cp1`: `kubeadm init phase upload-certs --upload-certs` để lấy certificate key (có hạn 2 giờ), và `kubeadm token create --print-join-command`.
4. Trên `cp2`, rồi `cp3`: chạy lệnh join, thêm `--control-plane --certificate-key <KEY>`.
5. Xong thì gỡ từng node, `cp3` trước: chạy `kubeadm reset` **trên node đó** (để rút khỏi etcd), rồi `kubectl delete node cp3`, rồi xoá VM. Lặp lại với `cp2`.

> **Giới hạn:** `k8s-api` vẫn trỏ cố định vào `cp1`, nên tắt `cp1` là mất đường vào API. Muốn chuyển dự phòng thật thì cần thêm kube-vip hoặc HAProxy.
> Ở bài này **không** khôi phục riêng `cp1` bằng snapshot khi `cp2`, `cp3` còn trong etcd.

### Bài 4: Sao lưu và khôi phục etcd
Chụp dữ liệu bằng `etcdctl snapshot save`, xoá thử một namespace, rồi khôi phục bằng `etcdutl snapshot restore`.

### Bài 5: Tự làm hỏng rồi sửa
- Dừng kubelet trên `w1`.
- Sửa sai một dòng trong `/etc/kubernetes/manifests/kube-apiserver.yaml`.
- Đổi sai địa chỉ server trong `/etc/kubernetes/kubelet.conf`.
- Đưa CoreDNS về 0 replica.

### Đối chiếu với đề cương CKA (v1.37)

| Phần | Tỷ trọng | Cụm này hỗ trợ bằng |
|---|---|---|
| Troubleshooting | 30% | Bài 5, metrics-server |
| Kiến trúc, cài đặt, cấu hình | 25% | Bài 1 đến 4, Helm |
| Service và mạng | 20% | Calico, MetalLB, Traefik, Gateway API, CoreDNS |
| Workload và lập lịch | 15% | 2 worker, metrics-server cho HPA |
| Lưu trữ | 10% | local-path-provisioner |

## 8. Xử lý sự cố

| Hiện tượng | Kiểm tra | Cách sửa |
|---|---|---|
| VM không có IP | `incus list`, `sudo ufw status` | Chạy lại ba dòng `ufw` ở GĐ 1 |
| VM có IP nhưng không ra Internet | `incus exec w1 -- curl -I https://pkgs.k8s.io` | Kiểm tra `ufw route`; Docker cũng có thể chặn FORWARD; thử tắt VPN Cloudflare WARP |
| Pool lỗi sau khi mở máy | `findmnt /var/lib/incus/disks` | `sudo mount /var/lib/incus/disks`, rồi `sudo systemctl restart incus` |
| VM không khởi động | `incus info cp1 --show-log`, `free -h` | Thường do thiếu RAM: đóng bớt tab trình duyệt |
| SSH báo `Too many authentication failures` | `ssh-add -l` có nhiều key | Thêm `-o IdentitiesOnly=yes` như ở bước 2.5 |
| Node `NotReady` | `journalctl -u kubelet -n 50` trên node đó | Xem containerd, swap và Calico |
| `kubeadm init` treo ở bước chờ API | `crictl ps -a`, `crictl logs <id>` (cài `cri-tools` trước, node chưa có sẵn) | Thường do sai cgroup hoặc CRI trong `config.toml` |
| Node mới join không thấy API | `getent hosts k8s-api` | Thêm lại dòng trong `/etc/hosts` |
| `EXTERNAL-IP` là `<pending>` | `kubectl -n metallb-system get pods,ipaddresspool` | Áp dụng lại phần cấu hình ở 6.3 |
| `/home` hoặc pool gần đầy | `incus storage info k8s`, `df -h /home` | Xoá snapshot cũ **trước khi** đầy; pool đầy có thể làm hỏng ổ VM |

Muốn làm lại kubeadm trên một node: chạy `kubeadm reset -f`, xoá `/etc/cni/net.d`, rồi khởi động lại VM. Nếu có snapshot thì khôi phục snapshot nhanh và sạch hơn.

## 9. Gỡ sạch

**Xoá vĩnh viễn cụm và mọi snapshot. Phải được chủ máy xác nhận.**

```bash
incus list      # xem lại, chỉ xoá đúng các VM của cụm này
incus delete --force cp1 w1 w2
incus profile delete k8s
incus image list                      # image tải về cũng nằm trong pool
incus image delete <FINGERPRINT>      # lặp lại cho từng image của cụm
incus network delete k8sbr0
incus storage delete k8s
kubectl config delete-context incus-k8s
kubectl config delete-cluster incus-k8s
kubectl config delete-user incus-k8s-admin
```

Phần sudo, chỉ chạy khi `incus storage list` đã trống:
```bash
sudo umount /var/lib/incus/disks
sudo sed -i '\# /var/lib/incus/disks #d' /etc/fstab
sudo systemctl daemon-reload
sudo rmdir /home/incus-disks          # báo lỗi nếu còn dữ liệu, khi đó dừng lại
sudo ufw delete allow in on k8sbr0 to any port 67 proto udp
sudo ufw delete allow in on k8sbr0 to any port 53
sudo ufw route delete allow in on k8sbr0
```

## 10. Bảng tiến độ

| Giai đoạn | Trạng thái | Ngày | Ghi chú |
|---|---|---|---|
| Xoá kind, dọn Docker | Xong | 23/12/2026 | `/home` còn trống 60 GB |
| Dọn `/` (cần sudo) | Chưa chạy | | Không bắt buộc để dựng cụm |
| Khởi tạo project, viết code | Xong | 23/12/2026 | |
| GĐ 0: Kiểm tra máy | Xong | 23/12/2026 | |
| GĐ 1: Chuẩn bị host | Xong | 23/12/2026 | Chủ máy tự chạy |
| GĐ 2: Pool, mạng, VM | Xong | 23/12/2026 | Khoảng 2 phút |
| GĐ 3 đến 5: Cài cụm | Xong | 23/12/2026 | Khoảng 3.5 phút, 3 node v1.36.8 |
| GĐ 6: Addon | Xong | 23/12/2026 | Khoảng 1.5 phút, Traefik ở 10.20.0.200 |
| GĐ 7: Nghiệm thu | Gần xong | 23/12/2026 | Snapshot `clean-1.36`; còn thử khởi động lại máy chủ |

## Nguồn

- [Incus: LVM](https://linuxcontainers.org/incus/docs/main/reference/storage_lvm/), [Incus: btrfs](https://linuxcontainers.org/incus/docs/main/reference/storage_btrfs/), [Incus: firewall và Docker](https://linuxcontainers.org/incus/docs/main/howto/network_bridge_firewalld/)
- [Container runtime](https://kubernetes.io/docs/setup/production-environment/container-runtimes/), [Nâng cấp kubeadm](https://kubernetes.io/docs/tasks/administer-cluster/kubeadm/kubeadm-upgrade/), [HA với kubeadm](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/high-availability/)
- [Yêu cầu của Calico](https://docs.tigera.io/calico/latest/getting-started/kubernetes/requirements)
- [Đề cương CKA](https://github.com/cncf/curriculum), [Phiên bản dùng trong kỳ thi](https://docs.linuxfoundation.org/tc-docs/certification/tips-cka-and-ckad)
