# 稿件追踪 · Manuscript Tracker

简体中文 · [English](README.en.md)

在一个自托管控制台里查看 **Elsevier** 和 **Springer Nature** 的投稿进度。可以给每篇稿件设置不同的检查周期，查看审稿邀请、接受邀请和已收报告数的变化，并在进度更新时收到邮件。

![中文稿件总览，展示两个平台的稿件、审稿指标和独立检查时间](docs/screenshots/overview-zh.png)

## 使用方式

1. **接入稿件**。在「稿件总览」粘贴 Elsevier 追踪链接或 UUID。Springer Nature 通过「Springer 账号」添加账号，支持 Springer 邮箱密码或 ORCID 登录。首次使用 ORCID 请先在 [Springer 投稿页](https://submission.springernature.com/your-submissions) 登录并授权。
2. **安排检查**。在卡片上点击蓝色周期即可调频，最短 10 分钟。暂停后仍可手动检查。Springer 会按账号定期发现新稿件。
3. **设置通知**。在「邮箱推送」保存 SMTP 设置并发送测试邮件。首次成功检查只建立基线，后续状态、阶段、官方说明、审稿人数或时间线变化才会触发自动提醒。收件人依次取稿件、Springer 账号、全局默认、管理员邮箱中第一个有值的配置。
4. **切换语言**。点击右上角地球图标，选择跟随系统、简体中文或 English。界面首选项保存在当前浏览器。稿件状态、阶段与官方时间线始终以英文显示。邮件语言在「邮箱推送」中独立设置，默认简体中文。切换界面语言不会改写稿件快照或发送提醒。

## 界面预览

以下截图使用虚构的演示稿件和示例邮箱。

![英文暗色模式下的紧凑列表](docs/screenshots/list-en.png)

| 稿件详情与审稿时间线 | 邮件语言与投递记录 | 移动端 |
| --- | --- | --- |
| [![单篇详情](docs/screenshots/detail-zh.png)](docs/screenshots/detail-zh.png) | [![邮箱配置](docs/screenshots/email-zh.png)](docs/screenshots/email-zh.png) | [![手机总览](docs/screenshots/mobile-en.png)](docs/screenshots/mobile-en.png) |

## 从源码启动

准备 Python 3.13、uv 和 Node.js 22.12+（含 npm）。在仓库根目录执行以下命令。

```sh
cd front
npm ci
npm run build
cd ../backend
uv sync --locked
uv run python main.py
```

访问 [http://127.0.0.1:5000](http://127.0.0.1:5000)，创建唯一管理员。首次初始化前请限制外部访问。构建完成后 Flask 直接提供前端资源，以后只需在 `backend/` 运行 `uv run python main.py`。

## 服务器部署

在完成前端构建的电脑上，进入 `backend/` 运行 `uv run python package_release.py`。将生成的 `releases/tracker-backend.tar.gz` 上传到服务器，在目标目录运行以下命令。服务器只需 Python 环境和 uv。

```sh
tar -xzf tracker-backend.tar.gz
cd backend
uv sync --locked --no-dev
uv run --no-dev gunicorn -c gunicorn.conf.py 'app:create_app()'
```

使用单个 Gunicorn worker，避免重复调度。对外提供服务时请配置 HTTPS。详见[后端部署、环境变量与 Nginx 示例](backend/README.md)及[前端开发说明](front/README.md)。

默认数据文件是 `backend/data/tracker.db`。建议生产环境用 `TRACKER_DB` 指定独立持久化目录。Springer 和 ORCID 凭据、会话以及 SMTP 密码使用 AES-256-GCM 加密。未设置 `AES_SECRET_KEY` 时密钥随数据库保存，能访问数据库的人也能拿到密钥。若使用外部密钥，请在首次启动前配置恰好 32 字节的值，并与数据库分开备份。升级时保留原数据库及原密钥。

## 开发与验证

```sh
cd backend
uv run pytest -v
TRACKER_START_SCHEDULER=0 TRACKER_DB=:memory: uv run gunicorn --check-config -c gunicorn.conf.py 'app:create_app()'
cd ../front
npm run build
```


本项目为独立工具。请只接入你有权访问的稿件和账号。平台登录策略或页面结构变化可能影响同步，最终审稿状态以出版社为准。
