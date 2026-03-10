# Notes: Vanilla Extract Theme Migration

## Sources

### Source 1: Vanilla Extract via Context7
- Library: `/vanilla-extract-css/vanilla-extract`
- Key points:
  - `createThemeContract` defines the token shape.
  - `createTheme` creates typed theme classes from a contract.
  - `createGlobalTheme` can apply a contract globally, but theme classes are better for future variants.
  - `assignInlineVars` exists for runtime token assignment, but is not required for this first pass.

### Source 2: Chakra UI via Context7
- Library: `/chakra-ui/chakra-ui`
- Key points:
  - Chakra can consume external token values and CSS variables.
  - A practical migration path is to keep Chakra components while centralizing raw values in an external token source.

## Synthesized Findings

### Recommended Migration Shape
- Add Vanilla Extract with Vite plugin support.
- Create a token contract with semantic color tokens first.
- Define a dark theme class as the initial concrete theme.
- Apply the theme class once near the app root.
- Replace repeated hardcoded dark colors in the active shell and theme extension with shared token values.

### Low-Risk First Slice
- `app.tsx` or root layout: apply the generated theme class.
- `theme/index.ts`: import shared token values for Chakra component theme defaults.
- `components/layout.tsx`: use token values for sidebar, header, and canvas.
- `pages/login.tsx`, `pages/dashboard.tsx`, `pages/profile.tsx`, `pages/domains.tsx`: replace repeated hardcoded panel colors.
