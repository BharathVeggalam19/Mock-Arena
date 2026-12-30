import type {
  Achievement,
  AIJob,
  AIJobPreviewResponse,
  AIProviderName,
  AnswerSaveItem,
  ApproveJobPayload,
  ApproveJobResponse,
  AssessmentCreatePayload,
  AssessmentSummary,
  AttemptResult,
  AttemptState,
  CodeSubmission,
  CodingQuestionPublic,
  DocumentQuestionsResponse,
  DocumentStatusInfo,
  DocumentSummary,
  GenerateQuestionsPayload,
  InterviewCreatePayload,
  InterviewFeedback,
  InterviewSessionState,
  InterviewSessionSummary,
  InterviewStatsSummary,
  InterviewTurnResponse,
  Question,
  QuestionCreatePayload,
  SaveAnswersResponse,
  TokenResponse,
  Topic,
  UserMe,
  UserProgress,
} from "../types/api";

const API_BASE = "/api/v1";
const ACCESS_KEY = "mockai_access_token";
const REFRESH_KEY = "mockai_refresh_token";

export function getStoredTokens(): { access: string | null; refresh: string | null } {
  return {
    access: localStorage.getItem(ACCESS_KEY),
    refresh: localStorage.getItem(REFRESH_KEY),
  };
}

export function setStoredTokens(tokens: TokenResponse): void {
  localStorage.setItem(ACCESS_KEY, tokens.access_token);
  localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
}

export function clearStoredTokens(): void {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

async function refreshAccessToken(): Promise<string | null> {
  const { refresh } = getStoredTokens();
  if (!refresh) return null;

  const res = await fetch(`${API_BASE}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refresh }),
  });

  if (!res.ok) {
    clearStoredTokens();
    return null;
  }

  const tokens: TokenResponse = await res.json();
  setStoredTokens(tokens);
  return tokens.access_token;
}

async function apiFetch<T>(path: string, options: RequestInit = {}, retry = true): Promise<T> {
  const { access } = getStoredTokens();
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (access) {
    headers.set("Authorization", `Bearer ${access}`);
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });

  if (res.status === 401 && retry) {
    const newAccess = await refreshAccessToken();
    if (newAccess) {
      return apiFetch<T>(path, options, false);
    }
  }

  if (!res.ok) {
    const errBody = await res.json().catch(() => ({ detail: "Request failed" }));
    throw new Error(errBody.detail || `HTTP ${res.status}`);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return res.json() as Promise<T>;
}

export const authApi = {
  register(payload: {
    email: string;
    full_name: string;
    password: string;
    target_role: string;
    experience_level: string;
  }): Promise<TokenResponse> {
    return apiFetch<TokenResponse>(
      "/auth/register",
      { method: "POST", body: JSON.stringify(payload) },
      false
    );
  },

  login(payload: { email: string; password: string }): Promise<TokenResponse> {
    return apiFetch<TokenResponse>(
      "/auth/login",
      { method: "POST", body: JSON.stringify(payload) },
      false
    );
  },

  async logout(): Promise<void> {
    const { refresh } = getStoredTokens();
    try {
      await fetch(`${API_BASE}/auth/logout`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refresh || "" }),
      });
    } catch {
      // ignore network error on logout
    }
  },

  getMe(): Promise<UserMe> {
    return apiFetch<UserMe>("/users/me");
  },

  getProgress(): Promise<UserProgress> {
    return apiFetch<UserProgress>("/users/me/progress");
  },

  getAchievements(): Promise<Achievement[]> {
    return apiFetch<Achievement[]>("/users/me/achievements");
  },
};

export const questionBankApi = {
  listTopics(): Promise<Topic[]> {
    return apiFetch<Topic[]>("/topics");
  },

  createTopic(payload: { name: string; description?: string }): Promise<Topic> {
    return apiFetch<Topic>("/topics", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listQuestions(params?: {
    topic_id?: string;
    question_type?: string;
    difficulty?: string;
    search?: string;
  }): Promise<Question[]> {
    const qs = new URLSearchParams();
    if (params?.topic_id) qs.set("topic_id", params.topic_id);
    if (params?.question_type) qs.set("question_type", params.question_type);
    if (params?.difficulty) qs.set("difficulty", params.difficulty);
    if (params?.search) qs.set("search", params.search);
    const query = qs.toString();
    return apiFetch<Question[]>(`/questions${query ? `?${query}` : ""}`);
  },

  createQuestion(payload: QuestionCreatePayload): Promise<Question> {
    return apiFetch<Question>("/questions", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateQuestion(id: string, payload: Partial<QuestionCreatePayload>): Promise<Question> {
    return apiFetch<Question>(`/questions/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  deleteQuestion(id: string): Promise<void> {
    return apiFetch<void>(`/questions/${id}`, { method: "DELETE" });
  },
};

export const assessmentApi = {
  listAssessments(): Promise<AssessmentSummary[]> {
    return apiFetch<AssessmentSummary[]>("/assessments");
  },

  createAssessment(payload: AssessmentCreatePayload): Promise<AssessmentSummary> {
    return apiFetch<AssessmentSummary>("/assessments", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  startAssessment(assessmentId: string): Promise<AttemptState> {
    return apiFetch<AttemptState>(`/assessments/${assessmentId}/start`, {
      method: "POST",
    });
  },

  getAttempt(attemptId: string): Promise<AttemptState> {
    return apiFetch<AttemptState>(`/attempts/${attemptId}`);
  },

  saveAnswers(attemptId: string, answers: AnswerSaveItem[]): Promise<SaveAnswersResponse> {
    return apiFetch<SaveAnswersResponse>(`/attempts/${attemptId}/answers`, {
      method: "PUT",
      body: JSON.stringify({ answers }),
    });
  },

  submitAttempt(attemptId: string): Promise<AttemptResult> {
    return apiFetch<AttemptResult>(`/attempts/${attemptId}/submit`, {
      method: "POST",
    });
  },

  getResult(attemptId: string): Promise<AttemptResult> {
    return apiFetch<AttemptResult>(`/attempts/${attemptId}/result`);
  },
};

export const aiApi = {
  generateQuestions(payload: GenerateQuestionsPayload): Promise<AIJob> {
    return apiFetch<AIJob>("/ai/generate-questions", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getJob(jobId: string): Promise<AIJob> {
    return apiFetch<AIJob>(`/ai/jobs/${jobId}`);
  },

  getPreview(jobId: string): Promise<AIJobPreviewResponse> {
    return apiFetch<AIJobPreviewResponse>(`/ai/jobs/${jobId}/preview`);
  },

  regenerate(jobId: string, provider?: AIProviderName): Promise<AIJob> {
    return apiFetch<AIJob>(`/ai/jobs/${jobId}/regenerate`, {
      method: "POST",
      body: JSON.stringify({ provider: provider ?? null }),
    });
  },

  approve(jobId: string, payload: ApproveJobPayload): Promise<ApproveJobResponse> {
    return apiFetch<ApproveJobResponse>(`/ai/jobs/${jobId}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};

export const documentsApi = {
  upload(file: File, onProgress?: (pct: number) => void): Promise<DocumentSummary> {
    const attemptUpload = (token: string | null, canRetry: boolean): Promise<DocumentSummary> =>
      new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${API_BASE}/documents/upload`);
        if (token) {
          xhr.setRequestHeader("Authorization", `Bearer ${token}`);
        }
        xhr.upload.onprogress = (evt) => {
          if (evt.lengthComputable && onProgress) {
            onProgress(Math.round((evt.loaded / evt.total) * 100));
          }
        };
        xhr.onload = () => {
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve(JSON.parse(xhr.responseText) as DocumentSummary);
          } else if (xhr.status === 401 && canRetry) {
            void refreshAccessToken().then((newAccess) => {
              if (!newAccess) {
                reject(new Error("Session expired. Please sign in again."));
                return;
              }
              attemptUpload(newAccess, false).then(resolve, reject);
            });
          } else {
            try {
              const err = JSON.parse(xhr.responseText);
              reject(new Error(err.detail || `Upload failed (${xhr.status})`));
            } catch {
              reject(new Error(`Upload failed (${xhr.status})`));
            }
          }
        };
        xhr.onerror = () => reject(new Error("Network error during upload"));
        const formData = new FormData();
        formData.append("file", file);
        xhr.send(formData);
      });

    return attemptUpload(getStoredTokens().access, true);
  },

  list(params?: { search?: string; status?: string }): Promise<DocumentSummary[]> {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.status) qs.set("status", params.status);
    const q = qs.toString();
    return apiFetch<DocumentSummary[]>(`/documents${q ? `?${q}` : ""}`);
  },

  getStatus(id: string): Promise<DocumentStatusInfo> {
    return apiFetch<DocumentStatusInfo>(`/documents/${id}/status`);
  },

  getQuestions(id: string): Promise<DocumentQuestionsResponse> {
    return apiFetch<DocumentQuestionsResponse>(`/documents/${id}/questions`);
  },

  approve(
    id: string,
    items: Array<{
      temp_id: string;
      topic_id: string;
      page_number: number;
      source_reference: string;
      title: string;
      prompt: string;
      question_type: string;
      difficulty: string;
      code_snippet: string | null;
      options: Array<{ id: string; text: string }> | null;
      correct_answer: Record<string, unknown>;
      explanation: string | null;
      marks: number;
    }>
  ): Promise<{ document_id: string; saved_question_ids: string[] }> {
    return apiFetch(`/documents/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ items }),
    });
  },

  generateSimilar(
    id: string,
    payload: {
      query?: string;
      topic_id: string;
      difficulty?: string;
      question_count?: number;
      question_types?: string[];
      provider?: AIProviderName;
    }
  ): Promise<AIJob> {
    return apiFetch<AIJob>(`/documents/${id}/generate-similar`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  delete(id: string): Promise<void> {
    return apiFetch<void>(`/documents/${id}`, { method: "DELETE" });
  },
};

export const codeApi = {
  getQuestion(questionId: string, attemptId?: string): Promise<CodingQuestionPublic> {
    const qs = attemptId ? `?attempt_id=${encodeURIComponent(attemptId)}` : "";
    return apiFetch<CodingQuestionPublic>(`/code/questions/${questionId}${qs}`);
  },

  runCode(payload: {
    question_id: string;
    attempt_id?: string | null;
    source_code: string;
    custom_input?: string | null;
  }): Promise<CodeSubmission> {
    return apiFetch<CodeSubmission>("/code/run", {
      method: "POST",
      body: JSON.stringify({ ...payload, language: "python" }),
    });
  },

  submitCode(payload: {
    question_id: string;
    attempt_id?: string | null;
    source_code: string;
  }): Promise<CodeSubmission> {
    return apiFetch<CodeSubmission>("/code/submit", {
      method: "POST",
      body: JSON.stringify({ ...payload, language: "python" }),
    });
  },

  getSubmission(submissionId: string): Promise<CodeSubmission> {
    return apiFetch<CodeSubmission>(`/code/submissions/${submissionId}`);
  },

  getHistory(params?: { question_id?: string; attempt_id?: string }): Promise<CodeSubmission[]> {
    const qs = new URLSearchParams();
    if (params?.question_id) qs.set("question_id", params.question_id);
    if (params?.attempt_id) qs.set("attempt_id", params.attempt_id);
    const q = qs.toString();
    return apiFetch<CodeSubmission[]>(`/code/submissions/history${q ? `?${q}` : ""}`);
  },
};

export const interviewsApi = {
  create(payload: InterviewCreatePayload): Promise<InterviewSessionSummary> {
    return apiFetch<InterviewSessionSummary>("/interviews", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  list(): Promise<InterviewStatsSummary> {
    return apiFetch<InterviewStatsSummary>("/interviews");
  },

  get(sessionId: string): Promise<InterviewSessionState> {
    return apiFetch<InterviewSessionState>(`/interviews/${sessionId}`);
  },

  start(sessionId: string): Promise<InterviewSessionState> {
    return apiFetch<InterviewSessionState>(`/interviews/${sessionId}/start`, {
      method: "POST",
    });
  },

  sendMessage(
    sessionId: string,
    payload: { content: string; idempotency_key?: string; code_submission_id?: string | null }
  ): Promise<InterviewTurnResponse> {
    return apiFetch<InterviewTurnResponse>(`/interviews/${sessionId}/message`, {
      method: "POST",
      body: JSON.stringify({ ...payload, channel: "text" }),
    });
  },

  finish(sessionId: string): Promise<InterviewFeedback> {
    return apiFetch<InterviewFeedback>(`/interviews/${sessionId}/finish`, {
      method: "POST",
    });
  },

  getFeedback(sessionId: string): Promise<InterviewFeedback> {
    return apiFetch<InterviewFeedback>(`/interviews/${sessionId}/feedback`);
  },
};
