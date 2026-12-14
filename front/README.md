# 稿件追踪控制台

简体中文 · [English](README.en.md)

Vue 3、TypeScript、Vite、Pinia、Vue Router 和 Tailwind CSS 前端。提供稿件总览、单篇监控配置、Springer 账号、邮箱推送和系统设置。浅色与暗黑主题使用浏览器本地存储保存。

## 本地启动

建议使用 Node.js 22.12 或更新的 LTS 版本。在 `backend/` 运行 `uv run python main.py` 后，从仓库根目录另开终端执行以下命令。

```sh
cd front
npm ci
npm run dev
```

打开终端显示的 Vite 地址，默认是 `http://localhost:5173`。开发服务器把 `/api` 请求转发到 `http://127.0.0.1:5000`。首次访问进入管理员初始化页。

## Springer ORCID 登录

在「Springer 账号」选择「ORCID 登录」，按提示先在 Springer 官方投稿页完成首次授权，再回到控制台填写凭据并验证。会话续期说明见 [后端 ORCID 文档](../backend/README.md#使用-orcid-连接-springer-账号)。

## 构建与部署

```sh
npm run build
```

构建先运行 `vue-tsc --noEmit`，再将静态资源写入 `../backend/frontend_dist/`。Flask 会在同一端口提供界面与 `/api`。从 `backend/` 运行 `uv run python main.py` 后，打开 `http://127.0.0.1:5000` 即可访问。

单独部署前端时，构建中可以设置 `VITE_API_BASE_URL=https://api.example.org`，并在后端通过 `TRACKER_CORS_ORIGINS` 允许前端来源。使用一体部署包时沿用默认的同源地址。打包步骤见 [后端部署文档](../backend/README.md#构建部署包)。

## 中英文切换

点击登录页、初始化页或顶部导航栏的地球按钮切换语言。浏览器使用 `tracker.locale` 保存 `system`、`zh-CN` 或 `en`。跟随系统时中文浏览器显示简体中文，其他语言显示英文。邮件语言在「邮箱推送」中独立保存。

界面使用 Vue I18n。修改文案时同步更新 `src/i18n/locales/en.ts` 和 `src/i18n/locales/zh-CN.ts`。在组件中调用 `t()`，动态选项使用 `computed()`，避免语言切换后保留旧标签。Springer Nature 和 Elsevier 的稿件状态、阶段与官方时间线以英文显示。
