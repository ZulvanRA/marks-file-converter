// Prints the mascot of the app as a standalone SVG, for packaging/make_icon.py
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
const vite = await createServer({ server: { middlewareMode: true }, appType: 'custom', logLevel: 'error' })
const { Mascot } = await vite.ssrLoadModule('/src/Mascot.tsx')
console.log(renderToStaticMarkup(createElement(Mascot, { size: 1000 })))
await vite.close()
