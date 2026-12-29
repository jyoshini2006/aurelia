import Editor, { loader } from '@monaco-editor/react'
import * as monaco from 'monaco-editor/editor/editor.api.js'
import 'monaco-editor/languages/definitions/python/register.js'
import 'monaco-editor/languages/definitions/sql/register.js'
import editorWorker from 'monaco-editor/editor/editor.worker.js?worker'

// Use the locally bundled Monaco editor with only the Python and SQL grammars.
// No CDN request is made at runtime.
const monacoGlobal = self as any
monacoGlobal.MonacoEnvironment = {
  getWorker() {
    return new editorWorker()
  },
}
loader.config({ monaco: monaco as any })

export default function CodeViewer({ code, language = 'python', height = 440 }: { code: string; language?: 'python' | 'sql' | string; height?: number }) {
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-[#100E19]" style={{ height }}>
      <Editor
        height="100%"
        language={language === 'sql' ? 'sql' : 'python'}
        value={code}
        theme="vs-dark"
        loading={<div className="flex h-full items-center justify-center text-xs text-sec">Loading local code viewer…</div>}
        options={{
          readOnly: true,
          minimap: { enabled: false },
          fontSize: 12.5,
          lineHeight: 19,
          fontFamily: 'JetBrains Mono, SFMono-Regular, Consolas, monospace',
          scrollBeyondLastLine: false,
          wordWrap: 'on',
          padding: { top: 14, bottom: 14 },
          renderLineHighlight: 'none',
          overviewRulerLanes: 0,
          hideCursorInOverviewRuler: true,
          scrollbar: { verticalScrollbarSize: 8, horizontalScrollbarSize: 8 },
          smoothScrolling: false,
          automaticLayout: true,
        }}
      />
    </div>
  )
}
