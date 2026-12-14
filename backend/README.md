# 稿件追踪后端

简体中文 · [English](README.en.md)

一个 SQLite 数据库统一保存 Elsevier 和 Springer Nature 的稿件、官方时间线、检查流水与邮件投递日志。首次访问从前端初始化管理员，后续通过 Bearer JWT 访问 API。每篇稿件可独立调整轮询周期、暂停或手动检查。

## 开发环境

使用 Python 3.13 和 uv。从仓库根目录执行以下命令。

```sh
cd backend
uv sync --locked
uv run python main.py
```

默认监听 `127.0.0.1:5000`。首次启动会创建 `backend/data/tracker.db`。可使用 `--host`、`--port`、`--db` 覆盖启动参数。

```sh
uv run python main.py --host 127.0.0.1 --port 5000 --db ./data/development.db
curl http://127.0.0.1:5000/api/setup/status
uv run pytest -v
```

构建前端后可直接打开 `http://127.0.0.1:5000`。需要热更新时可[单独启动 Vite](../front/README.md)。本地回放测试需要绑定回环地址端口，并使用脱敏 HTML 夹具验证两步登录。

## 使用 ORCID 连接 Springer 账号

1. 首次连接时，在本机浏览器打开 [Springer 官方投稿页](https://submission.springernature.com/your-submissions)，选择 ORCID 登录。如果出现授权页面，点击「Authorize access / 允许访问」，确认已经看到自己的稿件列表。
2. 回到追踪器，添加或编辑 Springer 账号，选择「ORCID 登录」。分别填写 Springer 投稿邮箱、ORCID 邮箱或 iD、ORCID 密码，再点击「验证并保存」。

服务器通过 HTTPS 验证后加密保存 ORCID 凭据及 Springer 会话，后续会优先复用会话，过期时自动尝试重新登录。ORCID 双重验证、人机验证和服务器 IP 风控都可能阻止自动续期。遇到首次授权提示时，可以在官方投稿页完成操作，再回到追踪器重试。

已有账号显示「补填 ORCID 凭据」时，直接编辑该账号。保持原 Springer 投稿邮箱即可保留稿件和历史。

## 环境变量

| 变量 | 用途 |
| --- | --- |
| `TRACKER_DB` | SQLite 路径。CLI 的 `--db` 优先。 |
| `AES_SECRET_KEY` | 可选的主密钥，按 UTF-8 编码必须恰好 32 字节。留空变量会被视为无效配置。未设置变量时，主密钥保存在 SQLite 中。恢复服务时应保留原密钥与数据库。 |
| `TRACKER_CORS_ORIGINS` | 逗号分隔的跨域前端来源，例如 `https://tracker.example.org`。同源部署无需设置。 |
| `TRACKER_START_SCHEDULER` | 默认 `1`，设置为 `0` 可关闭后台心跳。 |
| `HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY`、`NO_PROXY` | HTTPX 使用的环境代理。在控制台配置的全局代理优先于环境变量，Springer 账号专属代理优先于全局代理。 |

变更通知在快照提交后发出，失败可在邮件审计日志查询。连通性测试与单篇测试使用当前已保存的 SMTP 配置，可在启用自动提醒前使用。Outlook.com 官方 SMTP 要求 OAuth2。页面提供 Outlook 地址及端口预设，配置密码或授权码的方式适用于支持该认证方式的 SMTP 服务。[Microsoft SMTP 文档](https://support.microsoft.com/en-us/outlook/pop-imap-and-smtp-settings-for-outlook-com)

## 构建部署包

在有完整仓库的电脑上构建 Vue，再将静态资源和后端一起打包。默认使用同源 `/api`。

```sh
cd front
npm ci
npm run build
cd ../backend
uv export --locked --no-dev --no-emit-project --no-hashes --output-file requirements.txt
uv run python package_release.py
```

构建结果在 `backend/frontend_dist/`。发布包 `backend/releases/tracker-backend.tar.gz` 包含可直接部署的 `backend/` 目录。升级时保留原 SQLite 文件及其密钥配置。部署包仅包含应用文件和静态资源，可将源码构建与线上数据分开交付。

## 生产部署

在服务器解压发布包，使用 Python 3.13。用 pip 安装依赖后即可直接启动。

```sh
cd backend
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

也可使用 uv 启动 Gunicorn，从同一个端口提供页面、静态资源和 `/api`。

```sh
tar -xzf tracker-backend.tar.gz
cd backend
uv sync --locked --no-dev
uv run --no-dev gunicorn -c gunicorn.conf.py 'app:create_app()'
```

Gunicorn 默认监听 `127.0.0.1:5000`。一个 worker 运行一个 APScheduler。用于本地访问时也可运行 `uv run python main.py`。更新前端时重新构建部署包即可。

如通过 Nginx 提供 HTTPS，将所有路径转发给 Gunicorn。Vue 页面刷新、静态资源缓存和 API 路由由 Flask 处理。

```nginx
server {
    listen 443 ssl;
    server_name tracker.example.org;
    ssl_certificate /etc/letsencrypt/live/tracker.example.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/tracker.example.org/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Authorization $http_authorization;
        proxy_read_timeout 180s;
    }
}
```

部署后通过私有访问入口初始化管理员，并配置 SMTP。备份请使用 SQLite 的备份功能。使用环境主密钥时，需要单独保存原密钥。

## 界面与邮件语言

API 根据 `Accept-Language` 返回中文或英文的操作提示，缺省使用简体中文。响应通过 `Content-Language` 标注语言。稿件标题、官方状态、原始快照和已发邮件正文保留原文。

邮件语言单独保存在现有的 `system_settings` 表。可在邮箱推送页面设置，也可向 `PUT /api/settings` 提交 `{"notification_language":"en"}`。支持 `zh-CN`（默认）和 `en`。`PUT /api/smtp` 可以在同一个事务中一起保存 SMTP 参数与邮件语言。连通性测试、单篇测试、后台自动通知均使用该设置。
