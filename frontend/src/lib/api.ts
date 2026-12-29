import axios, { type AxiosProgressEvent } from 'axios'
import type {
  Analysis, AnalysisPlan, AnalysisResult, BenchmarkRun, ChatMessage, ChatSession, ColumnProfile, Dataset, DatasetProfile,
  DatasetVersion, PreviewResponse, SampleDataset, SystemStatus, TrafficForecast, TrafficHistory, TrafficSensor, TrafficSummary,
  VerificationReport,
} from './types'

export const http = axios.create({ baseURL: '/api/v1', timeout: 120_000 })

export function getErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data as any
    if (data?.error?.message) return data.error.message
    if (error.code === 'ECONNABORTED') return 'The request timed out. The analysis may still be running.'
    if (!error.response) return 'Cannot reach the AURELIA backend. Check that the server is running.'
    return error.message
  }
  if (error instanceof Error) return error.message
  return 'Something went wrong.'
}

async function data<T>(promise: Promise<{ data: { success: boolean; data: T } }>): Promise<T> {
  const response = await promise
  return response.data.data
}

export const api = {
  // system
  status: () => data<SystemStatus>(http.get('/system/status')),
  algorithms: () => data<Record<string, any>>(http.get('/system/algorithms')),
  knowledgeSearch: (q: string, topK = 4) => data<Record<string, any>>(http.get('/knowledge/search', { params: { q, top_k: topK } })),
  knowledgeDocuments: () => data<{ items: any[]; total: number }>(http.get('/knowledge/documents')),
  feedback: (payload: { analysis_id: string; rating: 'helpful' | 'not_helpful'; comment?: string }) => data<any>(http.post('/feedback', payload)),

  // datasets
  listDatasets: (page = 1, pageSize = 100, search?: string) =>
    data<{ items: Dataset[]; total: number; page: number; page_size: number }>(http.get('/datasets', { params: { page, page_size: pageSize, search } })),
  getDataset: (id: string) => data<Dataset & { version?: any }>(http.get(`/datasets/${id}`)),
  deleteDataset: (id: string) => data<{ deleted: boolean }>(http.delete(`/datasets/${id}`)),
  versions: (id: string) => data<{ items: DatasetVersion[] }>(http.get(`/datasets/${id}/versions`)),
  profile: (id: string) => data<DatasetProfile>(http.get(`/datasets/${id}/profile`)),
  quality: (id: string) => data<{ quality: DatasetProfile['quality']; issues: DatasetProfile['issues'] }>(http.get(`/datasets/${id}/quality`)),
  preview: (id: string, params: { page?: number; page_size?: number; sort_by?: string | null; order?: string; search?: string }) =>
    data<PreviewResponse>(http.get(`/datasets/${id}/preview`, { params })),
  column: (id: string, column: string) => data<ColumnProfile>(http.get(`/datasets/${id}/columns/${encodeURIComponent(column)}`)),
  suggestions: (id: string) => data<{ suggestions: string[] }>(http.get(`/datasets/${id}/suggestions`)),
  samples: () => data<{ items: SampleDataset[] }>(http.get('/sample-datasets')),
  loadSample: (key: string) => data<Dataset>(http.post(`/sample-datasets/${key}/load`)),
  uploadDataset: (file: File, onProgress?: (pct: number) => void, signal?: AbortSignal, datasetName?: string) => {
    const form = new FormData()
    form.append('file', file)
    if (datasetName) form.append('dataset_name', datasetName)
    return data<Dataset>(
      http.post('/datasets/upload', form, {
        timeout: 0,
        signal,
        onUploadProgress: (event: AxiosProgressEvent) => {
          if (onProgress && event.total) onProgress(Math.round((event.loaded / event.total) * 100))
        },
      }),
    )
  },
  cleanPreview: (id: string, operations: Record<string, any>[]) => data<any>(http.post(`/datasets/${id}/clean/preview`, { operations })),
  cleanApply: (id: string, previewId: string) => data<any>(http.post(`/datasets/${id}/clean/apply`, { preview_id: previewId, approved: true })),

  // analyses
  createAnalysis: (payload: { dataset_id: string; question: string; session_id?: string | null; explain_method?: boolean; show_code?: boolean; verification_required?: boolean }) =>
    data<Analysis>(http.post('/analyses', payload)),
  getAnalysis: (id: string) => data<Analysis>(http.get(`/analyses/${id}`)),
  listAnalyses: (limit = 100, trustLabel?: string) => data<{ items: Analysis[]; total: number }>(http.get('/analyses', { params: { limit, trust_label: trustLabel } })),
  getPlan: (id: string) => data<AnalysisPlan>(http.get(`/analyses/${id}/plan`)),
  editPlan: (id: string, overrides: Record<string, any>) => data<Analysis>(http.put(`/analyses/${id}/plan`, { overrides })),
  clarify: (id: string, answer: string) => data<Analysis>(http.post(`/analyses/${id}/clarify`, { answer })),
  approve: (id: string, planId: string, approved: boolean) => data<Analysis>(http.post(`/analyses/${id}/approve`, { plan_id: planId, approved })),
  execute: (id: string, planId: string) => data<{ analysis_id: string; execution_id: string; status: string; plan_id: string }>(http.post(`/analyses/${id}/execute`, { plan_id: planId })),
  cancel: (id: string) => data<Analysis>(http.post(`/analyses/${id}/cancel`)),
  result: (id: string) => data<AnalysisResult>(http.get(`/analyses/${id}/result`)),
  verification: (id: string) => data<VerificationReport>(http.get(`/analyses/${id}/verification`)),
  evidence: (id: string) => data<{ items: any[]; total: number }>(http.get(`/analyses/${id}/evidence`)),
  eventsUrl: (id: string, after = 0) => `/api/v1/analyses/${id}/events?after=${after}`,

  // sessions
  listSessions: (page = 1, pageSize = 20, search?: string) =>
    data<{ items: ChatSession[]; total: number; page: number; page_size: number }>(http.get('/sessions', { params: { page, page_size: pageSize, search } })),
  createSession: (payload: { title?: string; dataset_id?: string | null }) => data<ChatSession>(http.post('/sessions', payload)),
  getSession: (id: string) => data<ChatSession>(http.get(`/sessions/${id}`)),
  sessionMessages: (id: string) => data<{ session_id: string; title: string; messages: ChatMessage[]; total: number }>(http.get(`/sessions/${id}/messages`)),

  // traffic
  trafficSummary: () => data<TrafficSummary>(http.get('/traffic/summary')),
  trafficSensors: (params?: { region?: string; status?: string }) => data<{ items: TrafficSensor[]; total: number; is_sample: boolean }>(http.get('/traffic/sensors', { params })),
  trafficSensor: (id: string) => data<TrafficSensor>(http.get(`/traffic/sensors/${id}`)),
  trafficHistory: (id: string, hours = 24, interval = '15m') => data<TrafficHistory>(http.get(`/traffic/sensors/${id}/history`, { params: { hours, interval } })),
  trafficForecast: (sensorId: string, horizon: 15 | 30 | 60) => data<TrafficForecast>(http.post('/traffic/forecasts', { sensor_id: sensorId, horizon_minutes: horizon, model_preference: 'automatic' })),
  trafficForecastResult: (id: string) => data<TrafficForecast>(http.get(`/traffic/forecasts/${id}`)),

  // benchmarks
  runBenchmark: (payload: { benchmark_name?: string; categories?: string[] | null; systems?: string[] | null }) => data<BenchmarkRun>(http.post('/benchmarks/run', payload)),
  listBenchmarks: (page = 1, pageSize = 20) => data<{ items: BenchmarkRun[]; total: number; page: number; page_size: number }>(http.get('/benchmarks', { params: { page, page_size: pageSize } })),
  getBenchmark: (id: string) => data<BenchmarkRun>(http.get(`/benchmarks/${id}`)),
}
