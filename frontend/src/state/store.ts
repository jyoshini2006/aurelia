import { create } from 'zustand'
import { persist } from 'zustand/middleware'

interface AppState {
  activeTab: string
  activeDatasetId: string | null
  activeSessionId: string | null
  activeAnalysisId: string | null
  sidebarCollapsed: boolean
  evidencePanelOpen: boolean
  setActiveTab: (tab: string) => void
  setActiveDatasetId: (id: string | null) => void
  setActiveSessionId: (id: string | null) => void
  setActiveAnalysisId: (id: string | null) => void
  setSidebarCollapsed: (collapsed: boolean) => void
  toggleSidebar: () => void
  setEvidencePanelOpen: (open: boolean) => void
  startNewChat: () => void
  resetWorkspace: () => void
}

export const useAppStore = create<AppState>()(
  persist(
    (set, get) => ({
      activeTab: 'data',
      activeDatasetId: null,
      activeSessionId: null,
      activeAnalysisId: null,
      sidebarCollapsed: false,
      evidencePanelOpen: false,
      setActiveTab: (tab) => set({ activeTab: tab }),
      setActiveDatasetId: (id) => {
        if (get().activeDatasetId === id) return
        set({ activeDatasetId: id, activeSessionId: null, activeAnalysisId: null })
      },
      setActiveSessionId: (id) => set({ activeSessionId: id }),
      setActiveAnalysisId: (id) => set({ activeAnalysisId: id }),
      setSidebarCollapsed: (collapsed) => set({ sidebarCollapsed: collapsed }),
      toggleSidebar: () => set({ sidebarCollapsed: !get().sidebarCollapsed }),
      setEvidencePanelOpen: (open) => set({ evidencePanelOpen: open }),
      startNewChat: () => set({ activeSessionId: null, activeAnalysisId: null }),
      resetWorkspace: () => set({ activeTab: 'data', activeSessionId: null, activeAnalysisId: null, evidencePanelOpen: false }),
    }),
    {
      name: 'aurelia-ui-v1',
      partialize: (state) => ({
        activeTab: state.activeTab,
        activeDatasetId: state.activeDatasetId,
        activeSessionId: state.activeSessionId,
        activeAnalysisId: state.activeAnalysisId,
        sidebarCollapsed: state.sidebarCollapsed,
      }),
    },
  ),
)

export type ToastKind = 'success' | 'error' | 'info' | 'warning'
export interface ToastItem {
  id: string
  kind: ToastKind
  title: string
  message?: string
}

interface ToastState {
  toasts: ToastItem[]
  push: (kind: ToastKind, title: string, message?: string) => string
  dismiss: (id: string) => void
}

export const useToastStore = create<ToastState>((set, get) => ({
  toasts: [],
  push: (kind, title, message) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
    set({ toasts: [...get().toasts.slice(-3), { id, kind, title, message }] })
    window.setTimeout(() => get().dismiss(id), kind === 'error' ? 8000 : 5000)
    return id
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
}))

export const toast = {
  success: (title: string, message?: string) => useToastStore.getState().push('success', title, message),
  error: (title: string, message?: string) => useToastStore.getState().push('error', title, message),
  info: (title: string, message?: string) => useToastStore.getState().push('info', title, message),
  warning: (title: string, message?: string) => useToastStore.getState().push('warning', title, message),
}
