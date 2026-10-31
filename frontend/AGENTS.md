<!-- LOVABLE:BEGIN -->
> [!IMPORTANT]
> This project is connected to [Lovable](https://lovable.dev). Avoid rewriting
> published git history — force pushing, or rebasing/amending/squashing commits
> that are already pushed — as it rewrites history on Lovable's side and the
> user will likely lose their project history.
>
> Commits you push to the connected branch sync back to Lovable and show up in
> the editor, so keep the branch in a working state.
<!-- LOVABLE:END -->

## Architecture rules
- All backend HTTP goes through `src/lib/api/client.ts` + typed modules in `src/lib/api/`; pages never call fetch directly — keeps the proposed FastAPI contract in one place.
- Failed or unconfigured API calls surface `ApiError` states; never fall back to mock data — the platform must not fabricate analytical results.
- Domain types live in `src/types/domain.ts`; pure validation/business logic lives outside components (e.g. `src/features/*/draft.ts`) so it can be tested.
- App shell (sidebar + top bar) wraps `<Outlet />` in `__root.tsx`; nav items are defined once in `src/components/layout/nav.ts`.
- UI strings live only in `src/i18n/locales/*.ts` (en is the typed source shape; others must satisfy `Dictionary`); components use `useI18n().t(key)` — adding a language means adding a dictionary + `UI_LOCALES` entry, no component edits.
- Interface locale (UI_LOCALES) is separate from content languages (CONTENT_LANGUAGES, all "untested" until backend-verified); RTL is driven by `<html dir>` plus logical utilities (ms/ps/text-start) and `rtl:` flips on directional icons.
- Sidebar groups live in `NAV_GROUPS` (src/components/layout/nav.ts); `roles` controls visibility only — never treat it as authorization.
- Documented implementation status (architecture layers, inventory, releases) lives in `src/lib/dev-status.ts`; the proposed endpoint list lives in `API_CONTRACT` (src/lib/api/platform.ts) — Development pages read only from these so they never overstate status.
- Admin area (/admin/*) is gated by a shared username + password checked server-side in `src/lib/admin-gate.functions.ts` (ADMIN_USERNAME + ADMIN_PASSWORD + encrypted SESSION_SECRET cookie) — keeps the password out of the browser; it is a gate, not per-user auth.
- Strategic workspaces share session-only state in their parent route; no browser persistence or unverified HTTP execution is used — prevents false saved, approved, or AI-produced assessments before FastAPI verification.
- Comparison source attachments are in-memory only; PDF/Word extraction and explicit Arabic/English OCR run via lazy browser imports, never SSR or AI calls — keeps documents local and does not imply verified evidence or durable storage.
