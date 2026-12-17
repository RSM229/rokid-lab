# rokid-lab → Kubernetes 迁移手册（阶段 2）

对应 namespace：`rokid-lab`；集群：Docker Desktop 内置 Kubernetes（kind 模式）。

## 0. 前置检查

```powershell
kubectl get nodes          # 期望：docker-desktop  Ready
kubectl config current-context   # 期望：docker-desktop
```

## 1. 构建 K8s 专用后端镜像

compose 里 backend 靠 bind mount 挂源码，镜像本身没有代码；K8s 必须把源码烤进镜像：

```powershell
cd E:\rokid-lab
docker build -f cloud-backend\Dockerfile.k8s -t rokid-lab-backend:1.0 cloud-backend
```

Docker Desktop 的 K8s 与本地共用镜像库，所以 `imagePullPolicy: IfNotPresent` 会直接命中本地镜像。

## 2. 创建 namespace 与 Secret（密钥不进 YAML）

```powershell
cd E:\rokid-lab
kubectl apply -f k8s\00-namespace.yaml

# MySQL root 密码：从 .env 读，避免手抄
$pw = (Select-String -Path .env -Pattern '^MYSQL_ROOT_PASSWORD=(.*)$').Matches[0].Groups[1].Value
kubectl -n rokid-lab create secret generic mysql-secret --from-literal=MYSQL_ROOT_PASSWORD=$pw

# 后端密钥：直接用 .env 建 Secret（DB_PASSWORD / DATABASE_URL / 各 API Key）
kubectl -n rokid-lab create secret generic backend-secret --from-env-file=.env
```

> `DATABASE_URL` 里的主机名保持 `mysql`、端口 `3306`，与 K8s 内 Service `mysql` 一致，无需改。
> `backend-secret` 里多出来的键（如 `MYSQL_ROOT_PASSWORD`）对后端无害。

## 3. 部署 MySQL 并导入数据

```powershell
kubectl apply -f k8s\10-mysql.yaml
kubectl -n rokid-lab rollout status statefulset/mysql --timeout=180s

# 从 compose 的 lab 库导出并灌进 K8s MySQL（只读导出，不动 E 盘 compose 的库）
docker exec rokid-lab-mysql-1 sh -c 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --databases gdjl' > E:\rokid-lab\k8s\gdjl.sql
# 用 Secret 里的密码在 Pod 内执行导入
kubectl -n rokid-lab exec -i mysql-0 -- sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4' < E:\rokid-lab\k8s\gdjl.sql
```

## 4. 部署后端

```powershell
kubectl apply -f k8s\20-backend.yaml
kubectl -n rokid-lab get pods -w
# 期望：mysql-0、backend-xxxxx 均 Running/1-1

kubectl -n rokid-lab port-forward svc/backend 16181:8000
# 另开窗口验证
curl.exe -s http://localhost:16181/health
curl.exe -s http://localhost:16181/metrics | Select-Object -First 3
```

## 5. 自愈演示（面试素材）

```powershell
kubectl -n rokid-lab get pods -l app=backend
kubectl -n rokid-lab delete pod -l app=backend
kubectl -n rokid-lab get pods -w   # 立刻出现新 Pod，1/1 Running 后 Ctrl+C
```

## 6. 常见问题

- `ImagePullBackOff`：确认镜像名 `rokid-lab-backend:1.0` 存在（`docker images | Select-String rokid-lab-backend`），且 `imagePullPolicy: IfNotPresent`。
- `/health/ready` 失败：多数是 `DATABASE_URL`/`DB_PASSWORD` 与 `mysql` 不匹配或数据没导入，`kubectl -n rokid-lab logs deploy/backend --tail=50` 看日志。
- PVC Pending：确认 StorageClass（Docker Desktop 自带 `standard`）。
- 镜像拉取 EOF：Docker Desktop 仍开着 FlClash 的 TUN 模式时会出现，关掉 TUN 再拉。
- **镜像里没有代码（ModuleNotFoundError: No module named 'app'）**：`cloud-backend/.dockerignore` 只放行 `requirements.txt`（给 compose 基础镜像用的），`COPY . /app` 会把代码全排除掉。已新增 `cloud-backend/Dockerfile.k8s.dockerignore`（BuildKit 优先读取与 Dockerfile 同名的 ignore 文件），单独放行代码、排除 models/logs/uploads 等大目录。改完必须重新 build。
- **改了 Dockerfile 但 Pod 还是跑旧代码**：节点里已有同名 tag 的镜像，`IfNotPresent` 不会重新拉。删掉节点侧镜像再删 Pod 即可：
  ```powershell
  docker exec desktop-control-plane crictl rmi docker.io/library/rokid-lab-backend:1.0
  kubectl -n rokid-lab delete pod -l app=backend
  ```
- **Docker Desktop 的 K8s 启动报 `old API spec kubeadm.k8s.io/v1beta3`**：是内置默认版本 1.37.0 与 kubeadm 不兼容。先 `docker desktop stop`（不能只在设置里改），把 `%APPDATA%\Docker\settings-store.json` 的 `KubernetesNodesVersion` 改成 `1.36.1`，再手动启动 Docker Desktop；运行中改文件会被退出时回写覆盖。
- **K8s 里可正常访问的接口前缀是 `/api`**：登录是 `POST /api/auth/login`，健康检查是 `/health/live`、`/health/ready`。
- **port-forward 在 Pod 被删后会断**：自愈演示结束后重新执行一次 `kubectl -n rokid-lab port-forward svc/backend 16181:8000`。

## 7. 实测验收记录（2026-12-17 15:10）

| 项 | 结果 |
|---|---|
| 集群 | Docker Desktop kind 模式，node `desktop-control-plane` Ready，K8s **v1.36.1** |
| 镜像 | `rokid-lab-backend:1.0`（源码已烤进镜像，2.44GB） |
| Pod | `mysql-0` 与 `backend-5f7c99b98f-q9bhg` 均 Running / READY 1/1（无重启） |
| 探针 | `/health/live` 200、`/health/ready` 200 |
| 接口 | `POST /api/auth/login`（labadmin）200，返回 org_role=super_admin、project「演示工程（lab）」 |
| 自愈 | 删除 backend Pod 后 **7 秒**新 Pod 1/1 Running；删除 mysql-0 后 **28 秒**恢复且数据不丢 |
| 存储 | PVC `data-mysql-0` Bound 5Gi，StorageClass standard |
| 证据 | `k8s/evidence/`：pods-before/after.txt、pod-delete.txt、pvc-before/after.txt、mysql-pod-delete.txt、login-k8s.json |
