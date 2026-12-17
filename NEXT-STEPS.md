# E:\rokid-lab 接手步骤（复制完成之后）

> 环境：lab 副本在 `E:\rokid-lab`（约 205M），与 prod（D:\rokid\rokid，容器 rokid-*、端口 6081/3308/80）**并行不冲突**。
> lab 端口：backend 6181 / mysql 3318 / prometheus 9090 / grafana 3001 / alertmanager 9093 / loki 3100。
> 备份在 `E:\rokid-lab\.backups\`（compose / env / prometheus / alertmanager / promtail / datasource 原始版）。

## 0. 已完成（截至 12-17 10:17，直接验收即可）
- 复制完成：cloud-backend(170M，已排除 .venv/.local/__pycache__)、monitoring、nginx、web-admin、mobile-h5、scripts、.env、docker-compose.yml
- `docker-compose.yml` 重写为 9 服务：mysql、backend、prometheus、alertmanager、grafana、node-exporter、alert-sink、loki、promtail
- 监控配置寻址已改为 compose 服务名（prometheus.yml → backend:8000 / node-exporter:9100；alertmanager.yml → alert-sink:8080；datasource.yml / promtail.yml → loki:3100）
- 镜像走 `docker.m.daocloud.io` 镜像源拉齐（Prometheus v3.6.0、Alertmanager v0.27.0、Grafana 11.3.0、node-exporter v1.8.2、Loki 3.2.1、Promtail 3.2.1）
- `docker compose up -d` 9 容器全起；已验证：targets 2/2 up、8 条告警规则 loaded、`curl localhost:6181/metrics` 返回 200
- ⚠️ 遗留：backend 容器内的 prometheus-client 是 `docker compose exec` 临时装的（prod 老镜像缺此包），**容器重建会丢** → 见步骤 1.1

## 0.5 前端（H5 + web 端，12-17 已接通）
- `nginx` 服务已加入 lab compose：http `8081` / https `8443`
  - web 端（后台）：`http://localhost:8081/`
  - H5 端（移动）：`http://localhost:8081/mobile/`
- lab 的 `nginx/default.conf` upstream 已从三副本(rokid_glass-backend-*)改为单副本 `backend:8000`（原配置对不上 lab 容器名，会 502）
- 从 prod 导了一份数据库快照进 lab mysql（kb_chunks 360 行、roles 9 行；prod users 表本身为空）
- 注意：8080 被本机别的进程占用（PID 22036），所以用 8081；后端经 nginx：`/api/*`、`/health`、`/docs` 正常
- 前端是 dist 静态托管（web-admin/dist、mobile-h5/dist），不是 vite dev；改源码后需重新 build 再刷新

## 1. 第 1 步收尾（监控闭环）
### 1.1 固化 backend 镜像（持久修复）
1. 编辑 `E:\rokid-lab\docker-compose.yml` 的 backend 段：
   ```yaml
   backend:
     build: ./cloud-backend
     image: rokid-lab-backend:local
   ```
2. 执行：
   ```
   cd E:\rokid-lab
   docker compose build backend
   docker compose up -d backend
   curl http://localhost:6181/metrics | head -5
   ```
3. 期望：metrics 正常返回、容器内不再依赖临时 pip 安装

### 1.2 验收 + 截图（存 `E:\简历证明材料\02_技能佐证-监控\`）
1. `http://localhost:9090/targets` → gdjl-backend、node 两个 target 全 UP → 截图
2. `http://localhost:9090/rules` → 8 条规则 loaded → 截图
3. 造流量：`curl http://localhost:6181/docs` 连发 20 次（或 PowerShell `1..20 | % { curl.exe -s http://localhost:6181/docs }`）
4. `http://localhost:3001`（admin / admin，省事起见）→ GDJL 文件夹看板 → 截图
5. Grafana → Explore → Loki → 查询 `{job="gdjl-backend"}` → 有日志 → 截图

### 1.3 告警链路验证（核心面试素材）
```
cd E:\rokid-lab
docker compose stop backend
```
等约 1.5 分钟 → `http://localhost:9093` 看到 `GdjlBackendDown` Firing → 截图
```
docker compose exec alert-sink cat /app/var/logs/alerts.log
docker compose start backend
```
- 说明：`GdjlRedisDown` 在 lab 里可能常亮（lab 无 Redis），属预期，面试时能解释即可

### 1.4 停机/恢复
- 整栈停：`cd E:\rokid-lab && docker compose down`（只影响 lab，prod 不受影响）
- 整栈起：`cd E:\rokid-lab && docker compose up -d`

## 2. 第 2 步：K8s 迁移（1-2 周）
1. 开启 Kubernetes：Docker Desktop → Settings → Kubernetes → Enable Kubernetes → Apply & Restart；`kubectl get nodes` 看到 docker-desktop Ready
2. 新建 `E:\rokid-lab\k8s\`，写 manifests：
   - `00-namespace.yaml`：namespace rokid-lab
   - `10-mysql.yaml`：Secret(root 密码) + PVC + Deployment/StatefulSet + Service(mysql:3306，ClusterIP)
   - `20-backend.yaml`：Deployment + Service(backend:8000) + ConfigMap（.env 拆入，密钥走 Secret）+ `readinessProbe: httpGet /ready:8000` + `livenessProbe: httpGet /docs:8000` + resources requests/limits
3. `kubectl apply -f E:\rokid-lab\k8s\`
4. 验收：`kubectl -n rokid-lab get pods -w` 全 Running/READY 1/1；`kubectl -n rokid-lab port-forward svc/backend 6181:8000` → `curl localhost:6181/metrics` 正常
5. 监控进 K8s（二选一）：
   - Helm：`helm repo add prometheus-community https://prometheus-community.github.io/helm-charts && helm install kps prometheus-community/kube-prometheus-stack -n monitoring --create-namespace`
   - 或手动把 prometheus/grafana 的 Deployment 搬进去
   → `port-forward` Grafana 看 Pod 指标；`kubectl delete pod <backend-pod>` 观察自动重建（自愈）→ 截图
6. 截图上交：`kubectl get pods`、Grafana K8s 看板、Pod 自愈前后

## 3. 第 3 步：CI/CD 流水线（1 周）
1. `cd E:\rokid-lab\cloud-backend && git init`，`.gitignore` 排除 `.env / .venv / .local / __pycache__ / logs / tmp / exports / uploads`，推 GitHub
2. 本地镜像仓：`docker run -d -p 5000:5000 --name lab-registry docker.m.daocloud.io/library/registry:2`
3. GitHub Actions（`.github/workflows/ci.yml`）：push 触发 → 跑测试（`python run_regression.py` 或缺省 pytest）→ `docker build` → push 到镜像仓 → 部署到本地 K8s（自托管 runner 或本地脚本 `kubectl set image deployment/backend backend=... && kubectl rollout status`）
4. 验收：改一行代码 push → Actions 绿 → `kubectl -n rokid-lab get pods` 新镜像滚动完成 → 截图

## 4. 简历口径（只写真正做完的）
- 技能特长补：Kubernetes（Deployment/Service/Probe/ConfigMap/PVC）、Prometheus + Grafana + Alertmanager + Loki（实操，含 8 条告警规则）
- 项目经历补 1 卡：「监理通云原生改造：docker-compose → K8s 迁移；Prometheus+Grafana+Loki 监控告警体系（采集/看板/告警链路验证）；GitHub Actions CI/CD 流水线」
