# Frontend

React 19 + TypeScript + Vite + Tailwind v4 + Recharts. Served by nginx in Docker, which proxies `/api` to the backend.

```
src/
  main.tsx              entry
  app/App.tsx           page layout only
  api/                  typed backend client (SSE over POST with event ids, JSON GET)
  features/
    ask/                conversation: useAsk (history, stop, retry), useAbout, pure turnReducer,
                        AskBar (composer), TurnView, ActivityTimeline, WelcomeCard, SqlBlock, TurnFooter
    results/            ResultView (card: line/bar/table, export), ResultChart (area/bar, small multiples),
                        ResultTable, KpiTiles, chartTheme (validated palette)
    stats/              LiveStats (sidebar panel + mobile strip), useLiveStats
  components/ui/        primitives: Icon, Toast (+ toastContext), Menu, SegmentedControl, Callout, Skeleton,
                        Spinner, Markdown
  lib/                  format, export (PNG/SVG/CSV/TSV), clipboard, useMediaQuery
  types/                events.ts (SSE contract, mirrors backend agent/events.py), api.ts, turn.ts
```

State flows one way: `useAsk` streams `/api/ask` events into `applyEvent(turn, event)` (pure: drops duplicate
event ids, upserts activities and steps by id), and components render a `Turn`. Earlier finished turns are sent
as `history` so follow-up questions have context.

Served by unprivileged nginx on port 8080 from `nginx.conf.template` (`BACKEND_URL`, `NGINX_RESOLVER` env vars).

```bash
npm ci
npm run dev     # http://localhost:5173, proxies /api to localhost:8000
npm run build   # type-check + production build
npm run lint
```

If the dev page goes blank with "does not provide an export named …" after files were renamed, stop `npm run dev`, delete `node_modules/.vite` and start it again (the running server keeps the old module paths; Windows file names are case-insensitive).
