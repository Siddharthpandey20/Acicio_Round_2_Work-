import '@fontsource-variable/ibm-plex-sans'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import '@fontsource-variable/noto-sans-devanagari'
import '@fontsource-variable/noto-sans-tamil'
import './index.css'

import { QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode, Suspense, lazy } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes } from 'react-router'
import { ApiError } from './api'
import { Layout } from './Layout'
import { ChatPage } from './pages/Chat'
import { Overview } from './pages/Overview'
import { Queue } from './pages/Queue'
import { Empty, ToastHost } from './ui'
import { Workspace } from './pages/Workspace'

const Analytics = lazy(() => import('./pages/Analytics'))
const Settings = lazy(() => import('./pages/Settings'))
const Demo = lazy(() => import('./pages/Demo'))

const client: QueryClient = new QueryClient({
  queryCache: new QueryCache({
    // Any 401 means the desk session ended: ask for it again, which brings back the sign-in page.
    onError: (e, q) => { if (e instanceof ApiError && e.status === 401 && q.queryKey[0] !== 'session') client.invalidateQueries({ queryKey: ['session'] }) },
  }),
  defaultOptions: {
    queries: {
      staleTime: 2_000,
      retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status >= 400 && e.status < 500),
    },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <ToastHost>
        <BrowserRouter>
          <Suspense>
            <Routes>
              <Route path="/chat/:id" element={<ChatPage />} />
              <Route path="/demo" element={<Demo />} />
              <Route element={<Layout />}>
                <Route index element={<Overview />} />
                <Route path="queue" element={<Queue />} />
                <Route path="shipments/:awb" element={<Workspace />} />
                <Route path="analytics" element={<Analytics />} />
                <Route path="settings" element={<Settings />} />
                <Route
                  path="*"
                  element={
                    <Empty title="Page not found" action={<Link to="/" className="text-teal font-medium underline">Go to the overview</Link>}>
                      The link may be out of date.
                    </Empty>
                  }
                />
              </Route>
            </Routes>
          </Suspense>
        </BrowserRouter>
      </ToastHost>
    </QueryClientProvider>
  </StrictMode>,
)
