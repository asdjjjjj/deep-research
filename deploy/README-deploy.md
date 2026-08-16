# Ubuntu 服务器部署说明

本目录包含一键部署所需文件：

- `deploy.sh`：在服务器上执行的部署脚本（装依赖、起服务、配 Nginx、申请 HTTPS）
- `deepresearch.service`：systemd 服务单元
- `deepresearch.env.example`：生产环境变量模板
- `nginx-358471.xyz.conf`：线上 Nginx 站点配置参考（作品集 + /deep-research/ 子应用）

## 部署前置条件

1. Ubuntu 云服务器（20.04/22.04/24.04 均可），2C4G 起步；
2. 域名已解析到服务器公网 IP（A 记录）；
3. 云厂商安全组放行 **80** 和 **443** 端口；
4. 本机可 SSH 登录服务器。

## 部署流程（自动化）

```bash
# 1. 在服务器上创建临时目录并上传部署包
mkdir -p /tmp/deepresearch-deploy
# 上传目录结构（将以下内容上传到 /tmp/deepresearch-deploy）：
#   backend/                 后端源码（src/、requirements.txt）
#   www/                     网站根目录（作品集页面 + deep-research/ 子应用）
#   deploy.sh、deepresearch.service、deepresearch.env

# 2. 执行一键部署
cd /tmp/deepresearch-deploy
sudo bash deploy.sh your.domain.com your-email@example.com
```

脚本会自动完成：安装 Nginx/Python/certbot → 放置代码 → 创建虚拟环境并装依赖 →
配置 systemd 服务 → 配置 Nginx 反代 → 申请 Let's Encrypt 证书并强制 HTTPS。

## 线上目录结构

```
/srv/deepresearch/
├── backend/        后端服务（systemd 守护）
├── www/            网站根目录（Nginx root）
│   ├── index.html  个人作品集导航页（https://358471.xyz/）
│   ├── css/ js/    作品集静态资源
│   └── deep-research/  深度研究应用（https://358471.xyz/deep-research/）
└── notes/          研究笔记数据
```

作品集页面代码在本地 `portfolio/` 目录；新增作品只需编辑 `portfolio/js/projects.js`
中的 `PROJECTS` 数组（代码内有中文注释说明）。

## 关于 Cloudflare Tunnel（未备案域名的访问方案）

由于服务器位于中国大陆（阿里云 ECS），未完成 ICP 备案的域名会被阿里云网络层拦截。
当前线上通过 **Cloudflare Tunnel** 绕过该限制：

- 服务器安装 `cloudflared`，配置见 `trip-planner/deploy/cf-config.yml`；
- 隧道将 `358471.xyz` 的流量转发到本机 Nginx 内部端口 `127.0.0.1:8080`；
- 域名 DNS 记录为 CNAME 指向隧道（不再有 A 记录）；
- 维护命令：`systemctl status cloudflared` / `journalctl -u cloudflared -f`。

> 注意：走隧道时深度研究的长 SSE 流可能受 Cloudflare 100 秒代理超时影响；
> 完成 ICP 备案后可删除隧道、恢复 A 记录直连（并把 Nginx 的
> `listen 127.0.0.1:8080;` 移除）。

## 部署后的验证

```bash
curl https://你的域名/healthz        # 应返回 {"status":"ok"}
journalctl -u deepresearch -f        # 后端日志
systemctl status deepresearch        # 服务状态
```

浏览器打开 `https://你的域名`，提交研究主题，确认思考过程、执行步骤、最终报告正常。

## 日常维护

- 重启后端：`sudo systemctl restart deepresearch`
- 查看日志：`journalctl -u deepresearch -f`
- 更新代码：重新上传 `backend/` 与 `frontend/dist`，然后
  `sudo systemctl restart deepresearch && sudo systemctl reload nginx`
- 笔记数据目录：`/srv/deepresearch/notes`（建议定期备份）
- 证书自动续期：certbot 已配置定时任务，无需手动处理

## 手动部署（不想用脚本时）

后端：

```bash
cd /srv/deepresearch/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt gunicorn
sudo cp /tmp/deepresearch-deploy/deepresearch.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now deepresearch
```

Nginx 站点配置参考 `deploy.sh` 中的 server 块；证书：

```bash
sudo certbot --nginx -d 你的域名
```
