Auto-Renew-hostship

环境变量:
  
  HS_API_KEY       面板 Client API Key (ptlc_ 开头)           [必填]
  
  HS_SERVER_ID     服务器 identifier, 即 /server/xxx 里那段    [默认 c12fd5d9]
  
  HS_PANEL_URL     面板地址                                   [默认 https://panel.host-ship.com]
 
  RENEW_THRESHOLD  剩余天数 <= 该值时才续期                    [默认 4]
  
  TG_BOT_TOKEN     Telegram Bot Token                        [可选, 不填则不通知]
  
  TG_CHAT_ID       Telegram Chat ID                          [可选]

定时触发（cron-job.org 外部触发）:

  GitHub 原生 schedule 经常丢 tick（本仓库自 2026-11-28 起未再自动触发），
  因此改用 cron-job.org 外部触发 workflow_dispatch，workflow 里只保留
  workflow_dispatch，不再写 schedule。

  第一步：建专用 PAT
    打开 https://github.com/settings/personal-access-tokens/new
    - Token name: hostship-cron-trigger
    - Expiration: 1 年
    - Repository access: Only select repositories，只勾 Auto-Renew-hostship
    - Permissions -> Repository permissions -> Actions: Read and write（其他都不给）
    - 生成后复制 token（只显示一次），不要提交到仓库或发到公开渠道

  第二步：在 cron-job.org 建任务
    打开 https://console.cron-job.org/jobs/create（没账号先注册，免费），填：
    - Title: HostShip Auto Renew trigger
    - URL: https://api.github.com/repos/canmy777/Auto-Renew-hostship/actions/workflows/hostship-renew.yml/dispatches
    - Execution schedule: 选 Custom，时区 Asia/Shanghai，小时勾 7 和 19，
      分钟填 47，日期/星期全选（每天两次，北京 07:47 / 19:47）
    - Enable job: 打开

  第三步：Advanced 标签页
    - Request method: POST（默认 GET 会返回 404）
    - Headers 加 4 行：
        Authorization: Bearer <刚复制的PAT>
        Accept: application/vnd.github+json
        Content-Type: application/json
        X-GitHub-Api-Version: 2022-11-28
    - Request body: {"ref":"main"}
    - Requires HTTP authentication: 不要开

  第四步：保存并测试
    点 Create 保存，然后点 Test run。成功的话执行历史里显示 HTTP 204，
    GitHub 仓库 Actions 页会出现一次新的 workflow_dispatch 运行。

  报错对照：
    401 = token 填错或过期
    403 = PAT 没给 Actions 写权限或没选这个仓库
    404 = 方法不是 POST 或 URL 文件名写错
    422 = body 不是上面的 JSON 或 ref 不对

  注意：外部触发与原生 schedule 不要同时开，否则一天最多跑 4 次、
  Telegram 发 4 张卡。PAT 到期前记得续期并更新 cron-job.org 里的
  Authorization 头。
