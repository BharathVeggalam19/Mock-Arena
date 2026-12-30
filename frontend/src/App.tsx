import { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { AuthPage } from "./pages/AuthPage";
import { DashboardPage } from "./pages/DashboardPage";
import { PlannedModulePage } from "./pages/PlannedModulePage";

const AIQuestionGeneratorPage = lazy(() =>
  import("./pages/AIQuestionGeneratorPage").then((m) => ({ default: m.AIQuestionGeneratorPage }))
);
const AssessmentArenaPage = lazy(() =>
  import("./pages/AssessmentArenaPage").then((m) => ({ default: m.AssessmentArenaPage }))
);
const AssessmentsPage = lazy(() =>
  import("./pages/AssessmentsPage").then((m) => ({ default: m.AssessmentsPage }))
);
const AttemptResultPage = lazy(() =>
  import("./pages/AttemptResultPage").then((m) => ({ default: m.AttemptResultPage }))
);
const CodingArenaPage = lazy(() =>
  import("./pages/CodingArenaPage").then((m) => ({ default: m.CodingArenaPage }))
);
const DocumentsPage = lazy(() =>
  import("./pages/DocumentsPage").then((m) => ({ default: m.DocumentsPage }))
);
const InterviewFeedbackPage = lazy(() =>
  import("./pages/InterviewFeedbackPage").then((m) => ({ default: m.InterviewFeedbackPage }))
);
const InterviewsSetupPage = lazy(() =>
  import("./pages/InterviewsSetupPage").then((m) => ({ default: m.InterviewsSetupPage }))
);
const InterviewWorkspacePage = lazy(() =>
  import("./pages/InterviewWorkspacePage").then((m) => ({ default: m.InterviewWorkspacePage }))
);
const QuestionBankPage = lazy(() =>
  import("./pages/QuestionBankPage").then((m) => ({ default: m.QuestionBankPage }))
);

function RouteFallback() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#070b19] text-slate-300">
      <div className="h-8 w-8 animate-spin rounded-full border-2 border-indigo-500 border-t-transparent" />
    </div>
  );
}

function PublicOnlyAuth() {
  const { user, loading } = useAuth();
  if (loading) {
    return <RouteFallback />;
  }
  return user ? <Navigate to="/dashboard" replace /> : <AuthPage />;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Suspense fallback={<RouteFallback />}>
          <Routes>
            <Route path="/login" element={<PublicOnlyAuth />} />
            <Route
              path="/dashboard"
              element={
                <ProtectedRoute>
                  <DashboardPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/question-bank"
              element={
                <ProtectedRoute>
                  <QuestionBankPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/documents"
              element={
                <ProtectedRoute>
                  <DocumentsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/assessments"
              element={
                <ProtectedRoute>
                  <AssessmentsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/attempts/:attemptId"
              element={
                <ProtectedRoute>
                  <AssessmentArenaPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/attempts/:attemptId/result"
              element={
                <ProtectedRoute>
                  <AttemptResultPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/coding/:questionId"
              element={
                <ProtectedRoute>
                  <CodingArenaPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/ai-generator"
              element={
                <ProtectedRoute>
                  <AIQuestionGeneratorPage />
                </ProtectedRoute>
              }
            />
            <Route path="/practice" element={<Navigate to="/ai-generator" replace />} />
            <Route
              path="/interviews"
              element={
                <ProtectedRoute>
                  <InterviewsSetupPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/interviews/:sessionId"
              element={
                <ProtectedRoute>
                  <InterviewWorkspacePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/interviews/:sessionId/feedback"
              element={
                <ProtectedRoute>
                  <InterviewFeedbackPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/analytics"
              element={
                <ProtectedRoute>
                  <PlannedModulePage
                    title="Analytics & Insights"
                    phase="Phase 7"
                    description="Detailed performance breakdown across assessments, topic mastery, weak areas, and historical trends."
                    plannedCapabilities={[
                      "Topic-by-topic accuracy and speed metrics",
                      "Weakness detection based on real attempt history",
                      "Long-term XP, streak, and readiness tracking",
                    ]}
                  />
                </ProtectedRoute>
              }
            />
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </Suspense>
      </BrowserRouter>
    </AuthProvider>
  );
}
