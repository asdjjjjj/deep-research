#!/usr/bin/env bash
# 一键部署脚本（在 Ubuntu 服务器上以 root 执行）
# 用法：sudo bash deploy.sh your.domain.com [certbot邮箱]
set -euo pipefail

DOMAIN="${1:-}"
EMAIL="${2:-}"
APP_DIR="/srv/deepresearch"
BACKEND_DIR="${APP_DIR}/backend"
FRONTEND_DIR="${APP_DIR}/frontend"
WWW_DIR="${APP_DIR}/www"
SRC_DIR="/tmp/deepresearch-deploy"

if [ -z "${DOMAIN}" ]; then
  echo "用法: sudo bash deploy.sh your.domain.com [certbot邮箱]"
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive

echo "==> [1/8] 安装系统依赖"
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip nginx certbot python3-certbot-nginx

echo "==> [2/8] 放置项目文件"
install -d -m 755 "${APP_DIR}/notes"
rm -rf "${BACKEND_DIR}" "${FRONTEND_DIR}" "${WWW_DIR}"
install -d -m 755 "${BACKEND_DIR}" "${FRONTEND_DIR}" "${WWW_DIR}"
cp -r "${SRC_DIR}/backend/." "${BACKEND_DIR}/"
# 网站根目录：作品集页面 + deep-research/ 子应用
cp -r "${SRC_DIR}/www/." "${WWW_DIR}/"
cp "${SRC_DIR}/deepresearch.env" "${BACKEND_DIR}/.env"
chmod 600 "${BACKEND_DIR}/.env"

echo "==> [3/8] 安装后端 Python 依赖"
cd "${BACKEND_DIR}"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -r requirements.txt -q
.venv/bin/pip install gunicorn -q

echo "==> [4/8] 配置 systemd 服务"
install -m 644 "${SRC_DIR}/deepresearch.service" /etc/systemd/system/deepresearch.service
systemctl daemon-reload
systemctl enable --now deepresearch
sleep 3
systemctl --no-pager --lines=8 status deepresearch || true

echo "==> [5/8] 配置 Nginx"
cat > /etc/nginx/sites-available/deepresearch <<NGINX
server {
    listen 80;
    server_name ${DOMAIN};

    root ${WWW_DIR};
    index index.html;

    location /healthz {
        proxy_pass http://127.0.0.1:8000/healthz;
        proxy_set_header Host \$host;
    }

    location /research {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 600s;
        proxy_send_timeout 600s;
    }

    location /deep-research/ {
        try_files \$uri \$uri/ /deep-research/index.html;
    }

    location / {
        try_files \$uri \$uri/ /index.html;
    }
}
NGINX
ln -sf /etc/nginx/sites-available/deepresearch /etc/nginx/sites-enabled/deepresearch
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx

echo "==> [6/8] 验证后端健康检查"
curl -fsS http://127.0.0.1:8000/healthz || echo "警告：后端 healthz 未通过，请查看日志：journalctl -u deepresearch"

echo "==> [7/8] 申请 HTTPS 证书"
CERTBOT_ARGS=(--nginx -d "${DOMAIN}" --non-interactive --agree-tos --redirect)
if [ -n "${EMAIL}" ]; then
  CERTBOT_ARGS+=(-m "${EMAIL}")
else
  CERTBOT_ARGS+=(--register-unsafely-without-email)
fi
certbot "${CERTBOT_ARGS[@]}" || echo "certbot 未成功，可稍后手动执行：certbot --nginx -d ${DOMAIN}"

echo "==> [8/8] 部署完成"
echo "前端地址: https://${DOMAIN}"
echo "健康检查: https://${DOMAIN}/healthz"
echo "后端日志: journalctl -u deepresearch -f"
