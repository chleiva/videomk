// @ts-check
import { defineConfig } from 'astro/config';
import fs from 'node:fs';

import react from '@astrojs/react';

import tailwindcss from '@tailwindcss/vite';

// The official store badges that exist in public/badges (lib/stores.ts badgeFile): the web app draws a badge only for artwork that is there.
const badgeFiles = fs.existsSync('public/badges') ? fs.readdirSync('public/badges') : [];

// https://astro.build/config
export default defineConfig({
  integrations: [react()],

  vite: {
    plugins: [tailwindcss()],
    define: { __BADGE_FILES__: JSON.stringify(badgeFiles) },
    server: {
      port: 4321
    }
  }
});
