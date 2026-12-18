# Liquid Glass UI

These are the MIT sources from [Liquid Glass UI](https://liquidglass.onemorethink.dev/tr/docs/installation) used in the Transit prototype. They come from its Button, Action Button, Card and Tabs registry items, including the WebGL2 engine and Sweep. The app pins UI SDK core and React to 0.1.0-beta.13, as in that prototype. Vite includes the license in the Liquid Glass chunk.

The original drawing and animation code is unchanged. Two local compatibility changes apply.

- In glass-lens.tsx the two option selectors also recognize `[data-glass-option]` so navigation and map controls can keep native button semantics.
- In glass-wave-renderer.ts the canvas constructor parameter property uses an explicit field and assignment for TypeScript's `erasableSyntaxOnly`.

The checked-in utilities.css contains just the utility styles needed by this distribution. Run `sh vendor/liquid-glass/build-css.sh` from frontend/ after updating kit classes. It runs Tailwind CSS 4.3.5 in a temporary directory without applying a global reset or requiring Tailwind at application build time.

## Back to native controls

The pages reach the kit only through `src/components/ui/glass.tsx` and `src/components/ui/Action.tsx`. Building with `VITE_CONTROLS=plain` (see `frontend/.env.example`) replaces every control there with its native counterpart from `src/components/ui/plain.tsx`: native radios and buttons, plain cards, and no canvas. No page changes. `tests/unit/frontend/plainControls.test.tsx` covers it. Without the setting, a browser without WebGL 2 keeps the same controls with the flat colors of the stylesheet.
