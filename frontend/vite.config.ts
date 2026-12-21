import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// Vercel has no Vite development proxy. Fail before producing a broken SPA.
if (process.env.VERCEL === '1') {
  const env = loadEnv('production', process.cwd(), 'VITE_')
  if (
    !/^https:\/\/[a-z0-9.-]+(?::\d+)?\/api$/.test(
      env.VITE_API_BASE_URL ?? '',
    ) ||
    !/^https:\/\/[a-z0-9-]+\.supabase\.co\/?$/.test(
      env.VITE_SUPABASE_URL ?? '',
    ) ||
    !env.VITE_SUPABASE_PUBLISHABLE_KEY?.startsWith('sb_publishable_')
  ) {
    throw new Error(
      'Check the HTTPS API base ending in /api and the public Supabase settings.',
    )
  }
}

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [{ name: 'supabase', test: /node_modules[\\/]@supabase/ }],
        },
      },
    },
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        rewrite: (path) => path.replace(/^\/api\/health\b/, '/health'),
      },
    },
  },
})
