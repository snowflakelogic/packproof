import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  use: {
    baseURL: 'http://127.0.0.1:5173',
    channel: process.env.PLAYWRIGHT_CHANNEL,
    trace: 'off',
    screenshot: 'off',
    video: 'off',
  },
  webServer: [
    {
      command:
        'uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000',
      cwd: '../backend',
      url: 'http://127.0.0.1:8000/health',
    },
    {
      command: 'npm run dev -- --host 127.0.0.1 --port 5173 --strictPort',
      url: 'http://127.0.0.1:5173',
      env:
        process.env.LIVE_CATALOG === '1'
          ? {}
          : {
              VITE_SUPABASE_URL: 'https://example.invalid',
              VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_test',
            },
    },
  ],
})
