export interface UserProfile {
  target_role: string;
  experience_level: string;
  bio: string | null;
  skill_progress: Record<string, number>;
}

export interface UserRewards {
  xp: number;
  level: string;
  next_level: string | null;
  next_level_xp: number | null;
  current_streak: number;
  longest_streak: number;
  last_activity_date: string | null;
}

export interface UserMe {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
  profile: UserProfile;
  rewards: UserRewards;
}

export interface UserProgress {
  xp: number;
  level: string;
  next_level: string | null;
  next_level_xp: number | null;
  level_progress_percent: number;
  current_streak: number;
  longest_streak: number;
  assessments_completed: number;
  interviews_completed: number;
  skills: Record<string, number>;
}

export interface Achievement {
  code: string;
  title: string;
  description: string;
  xp_bonus: number;
  icon: string;
  unlocked: boolean;
  unlocked_at: string | null;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export type QuestionType = "mcq" | "coding" | "output_prediction" | "debugging";
export type DifficultyLevel = "easy" | "medium" | "hard";

export interface Topic {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  created_at: string;
}

export interface QuestionOption {
  id: string;
  text: string;
}

export interface Question {
  id: string;
  question_bank_id: string;
  topic_id: string;
  topic_name: string | null;
  created_by_user_id: string;
  question_type: QuestionType;
  difficulty: DifficultyLevel;
  title: string;
  prompt: string;
  code_snippet: string | null;
  options: QuestionOption[] | null;
  correct_answer: Record<string, unknown>;
  explanation: string | null;
  marks: number;
  source_type: string;
  created_at: string;
  updated_at: string;
}

export interface QuestionCreatePayload {
  topic_id: string;
  question_type: QuestionType;
  difficulty: DifficultyLevel;
  title: string;
  prompt: string;
  code_snippet?: string | null;
  options?: QuestionOption[] | null;
  correct_answer: Record<string, unknown>;
  explanation?: string | null;
  marks: number;
}

export interface AssessmentSummary {
  id: string;
  title: string;
  description: string | null;
  question_count: number;
  duration_minutes: number;
  total_marks: number;
  difficulty: string;
  topic_ids: string[];
  question_types: string[];
  randomize_questions: boolean;
  created_at: string;
  latest_attempt_id: string | null;
  latest_attempt_status: string | null;
}

export interface AssessmentCreatePayload {
  title: string;
  description?: string | null;
  question_count: number;
  duration_minutes: number;
  difficulty: "mixed" | DifficultyLevel;
  topic_ids: string[];
  question_types: QuestionType[];
  randomize_questions: boolean;
}

export interface AttemptQuestionItem {
  question_id: string;
  order_index: number;
  question_type: QuestionType;
  difficulty: DifficultyLevel;
  topic_name: string | null;
  title: string;
  prompt: string;
  code_snippet: string | null;
  options: QuestionOption[] | null;
  marks: number;
}

export interface SavedAnswerItem {
  question_id: string;
  answer_data: Record<string, unknown> | null;
  is_marked_for_review: boolean;
  updated_at: string;
}

export interface AttemptState {
  id: string;
  assessment_id: string;
  assessment_title: string;
  status: "in_progress" | "submitted" | "expired";
  started_at: string;
  expires_at: string;
  submitted_at: string | null;
  auto_submitted: boolean;
  server_now: string;
  remaining_seconds: number;
  total_marks: number;
  questions: AttemptQuestionItem[];
  answers: SavedAnswerItem[];
}

export interface AnswerSaveItem {
  question_id: string;
  answer_data?: Record<string, unknown> | null;
  is_marked_for_review?: boolean;
}

export interface SaveAnswersResponse {
  attempt_id: string;
  saved_count: number;
  server_now: string;
  remaining_seconds: number;
}

export interface ResultBreakdownItem {
  question_id: string;
  title: string;
  question_type: QuestionType;
  difficulty: DifficultyLevel;
  is_correct: boolean;
  marks_awarded: number;
  max_marks: number;
  user_answer: Record<string, unknown> | null;
  correct_answer: Record<string, unknown>;
  explanation: string | null;
}

export interface AttemptResult {
  id: string;
  attempt_id: string;
  assessment_id: string;
  assessment_title: string;
  status: string;
  auto_submitted: boolean;
  total_questions: number;
  answered_count: number;
  correct_count: number;
  obtained_marks: number;
  total_marks: number;
  percentage: number;
  xp_awarded: number;
  breakdown: ResultBreakdownItem[];
  created_at: string;
}

export type AIProviderName = "gemini" | "openai";
export type AIJobStatus = "queued" | "running" | "completed" | "failed" | "approved";
export type ValidationStatus = "valid" | "needs_review" | "rejected";

export interface GenerateQuestionsPayload {
  prompt: string;
  job_role: string;
  topic_id: string;
  difficulty: "easy" | "medium" | "hard" | "mixed";
  question_count: number;
  question_types: QuestionType[];
  duration_minutes: number;
  provider?: AIProviderName;
}

export interface TokenUsageSummary {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
}

export interface AIJob {
  id: string;
  status: AIJobStatus;
  provider: string;
  model_name: string;
  prompt_config: Record<string, unknown>;
  token_usage: TokenUsageSummary | null;
  error_message: string | null;
  total_generated: number;
  valid_count: number;
  needs_review_count: number;
  rejected_count: number;
  approved_question_ids: string[];
  created_at: string;
  completed_at: string | null;
}

export interface GeneratedQuestionPreview {
  temp_id: string;
  topic_id: string;
  topic_name: string;
  title: string;
  prompt: string;
  question_type: QuestionType;
  difficulty: DifficultyLevel;
  code_snippet: string | null;
  options: QuestionOption[] | null;
  correct_answer: Record<string, unknown>;
  explanation: string | null;
  marks: number;
  estimated_time_seconds: number;
  validation_status: ValidationStatus;
  validation_issues: string[];
  duplicate_of_id: string | null;
}

export interface AIJobPreviewResponse {
  job: AIJob;
  items: GeneratedQuestionPreview[];
}

export interface ApproveJobPayload {
  items: Array<{
    temp_id: string;
    title: string;
    prompt: string;
    question_type: QuestionType;
    difficulty: DifficultyLevel;
    code_snippet: string | null;
    options: QuestionOption[] | null;
    correct_answer: Record<string, unknown>;
    explanation: string | null;
    marks: number;
    estimated_time_seconds: number;
  }>;
  create_assessment: boolean;
  assessment_title?: string;
  duration_minutes?: number;
}

export interface ApproveJobResponse {
  job_id: string;
  saved_question_ids: string[];
  assessment_id: string | null;
}

export type DocumentStatus = "uploaded" | "processing" | "completed" | "failed";

export interface DocumentSummary {
  id: string;
  filename: string;
  file_type: string;
  file_size_bytes: number;
  status: DocumentStatus;
  progress_percent: number;
  page_count: number;
  ocr_pages_count: number;
  extracted_count: number;
  approved_count: number;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface DocumentStatusInfo {
  id: string;
  filename: string;
  status: DocumentStatus;
  progress_percent: number;
  page_count: number;
  ocr_pages_count: number;
  extracted_count: number;
  error_message: string | null;
  completed_at: string | null;
}

export interface ExtractedQuestionPreview {
  temp_id: string;
  page_number: number;
  source_reference: string;
  title: string;
  prompt: string;
  question_type: QuestionType;
  difficulty: DifficultyLevel;
  topic_name: string;
  code_snippet: string | null;
  options: QuestionOption[] | null;
  correct_answer: Record<string, unknown>;
  answer_uncertain: boolean;
  explanation: string | null;
  marks: number;
  validation_status: ValidationStatus;
  validation_issues: string[];
  duplicate_of_id: string | null;
}

export interface DocumentQuestionsResponse {
  document: DocumentSummary;
  questions: ExtractedQuestionPreview[];
}

export interface CodingExample {
  input: string;
  output: string;
  explanation?: string | null;
}

export interface CodingQuestionPublic {
  id: string;
  title: string;
  prompt: string;
  difficulty: string;
  topic_name: string | null;
  marks: number;
  problem_description: string;
  input_format: string | null;
  output_format: string | null;
  constraints: string | null;
  examples: CodingExample[];
  starter_code: string;
  function_signature: string | null;
  visible_test_cases: Array<{ input: string; expected_output: string }>;
  hidden_test_cases_count: number;
  time_limit_seconds: number;
  memory_limit_mb: number;
}

export interface TestCaseResultItem {
  case_id: string;
  is_hidden: boolean;
  passed: boolean;
  status: string;
  execution_time_ms: number;
  stdout: string | null;
  stderr: string | null;
  expected_output: string | null;
}

export interface CodeSubmission {
  id: string;
  question_id: string;
  attempt_id: string | null;
  mode: "run" | "submit";
  language: string;
  source_code: string;
  custom_input: string | null;
  status:
    | "queued"
    | "running"
    | "accepted"
    | "wrong_answer"
    | "runtime_error"
    | "time_limit_exceeded"
    | "memory_limit_exceeded"
    | "internal_error";
  passed_test_cases: number;
  total_test_cases: number;
  marks_awarded: number;
  max_marks: number;
  execution_time_ms: number | null;
  memory_used_kb: number | null;
  stdout: string | null;
  stderr: string | null;
  test_results: TestCaseResultItem[];
  is_final_submission: boolean;
  created_at: string;
  completed_at: string | null;
}

export type InterviewType = "technical" | "hr" | "coding" | "mixed";
export type InterviewDifficulty = "easy" | "medium" | "hard" | "mixed";
export type InterviewExperience = "fresher" | "0-1 years" | "1-2 years";
export type InterviewQuestionSource = "ai" | "question_bank" | "documents" | "rag";

export interface InterviewCreatePayload {
  role: string;
  experience_level: InterviewExperience;
  difficulty: InterviewDifficulty;
  interview_type: InterviewType;
  duration_minutes: 15 | 30 | 45 | 60;
  question_count: number;
  question_source: InterviewQuestionSource;
  topic_ids: string[];
  document_id?: string | null;
  provider?: AIProviderName;
}

export interface InterviewQuestion {
  id: string;
  source_question_id: string | null;
  parent_question_id: string | null;
  order_index: number;
  question_type: string;
  difficulty: string;
  topic_name: string;
  question_text: string;
  code_snippet: string | null;
  coding_metadata: Record<string, unknown> | null;
  is_follow_up: boolean;
  status: string;
  asked_at: string | null;
}

export interface InterviewMessage {
  id: string;
  interview_question_id: string | null;
  role: "interviewer" | "candidate" | "system";
  content: string;
  channel: string;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface InterviewEvaluation {
  id: string;
  interview_question_id: string;
  candidate_message_id: string;
  code_submission_id: string | null;
  rubric_weights: Record<string, number>;
  dimension_scores: Record<string, number>;
  overall_score: number;
  correct_points: string[];
  missing_concepts: string[];
  incorrect_statements: string[];
  suggested_answer: string;
  feedback: string;
  difficulty_adjustment: string;
  created_at: string;
}

export interface InterviewSessionSummary {
  id: string;
  role: string;
  experience_level: string;
  difficulty: string;
  current_difficulty: string;
  interview_type: string;
  duration_minutes: number;
  question_count: number;
  question_source: string;
  status: "configured" | "in_progress" | "paused" | "completed" | "expired" | "abandoned";
  current_question_index: number;
  started_at: string | null;
  expires_at: string | null;
  completed_at: string | null;
  overall_score: number | null;
  xp_awarded: number;
  created_at: string;
}

export interface InterviewSessionState {
  session: InterviewSessionSummary;
  server_now: string;
  remaining_seconds: number;
  current_question: InterviewQuestion | null;
  questions: InterviewQuestion[];
  messages: InterviewMessage[];
}

export interface InterviewTurnResponse {
  session: InterviewSessionSummary;
  server_now: string;
  remaining_seconds: number;
  candidate_message: InterviewMessage;
  evaluation: InterviewEvaluation;
  interviewer_message: InterviewMessage;
  current_question: InterviewQuestion | null;
  is_completed: boolean;
}

export interface InterviewFeedback {
  session: InterviewSessionSummary;
  overall_score: number;
  dimension_averages: Record<string, number>;
  strengths: string[];
  weaknesses: string[];
  recommendations: string[];
  summary: string;
  evaluations: InterviewEvaluation[];
  questions: InterviewQuestion[];
}

export interface InterviewStatsSummary {
  interviews_completed: number;
  best_score: number | null;
  average_score: number | null;
  sessions: InterviewSessionSummary[];
}
