/**
 * API client for the Python FastAPI backend.
 * Handles REST calls and SSE (Server-Sent Events) streaming
 * for real-time agent pipeline updates.
 */

import type {
  LoanApplication,
  LoanType,
  ApplicantInfo,
  ChatMessage,
  AgentActivity,
  DashboardStats,
  ApplicationStatus,
  ApprovalConfig,
  ExtractedDocumentData,
} from '@/types/loan';

const API_BASE = '/api';

/* ────────────────── helpers ────────────────── */

async function fetchJSON<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }
  return res.json() as Promise<T>;
}

/**
 * Map snake_case fields from the Python backend to the camelCase
 * TypeScript interface used by the frontend.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function mapApplication(raw: any): LoanApplication {
  return {
    id: raw.id,
    applicationNumber: raw.application_number ?? raw.applicationNumber ?? '',
    loanType: raw.loan_type ?? raw.loanType,
    requestedAmount: raw.requested_amount ?? raw.requestedAmount,
    requestedTenureMonths: raw.requested_tenure_months ?? raw.requestedTenureMonths,
    purpose: raw.purpose ?? '',
    applicant: {
      fullName: raw.applicant?.full_name ?? raw.applicant?.fullName ?? '',
      email: raw.applicant?.email ?? '',
      phone: raw.applicant?.phone ?? '',
      dateOfBirth: raw.applicant?.date_of_birth ?? raw.applicant?.dateOfBirth ?? '',
      gender: raw.applicant?.gender ?? 'male',
      address: raw.applicant?.address ?? '',
      city: raw.applicant?.city ?? '',
      state: raw.applicant?.state ?? '',
      pincode: raw.applicant?.pincode ?? '',
      employmentType: raw.applicant?.employment_type ?? raw.applicant?.employmentType ?? 'salaried',
      annualIncome: raw.applicant?.annual_income ?? raw.applicant?.annualIncome ?? 0,
    },
    currentStage: raw.current_stage ?? raw.currentStage,
    status: raw.status,
    kyc: raw.kyc ? {
      aadhaar: raw.kyc.aadhaar,
      pan: raw.kyc.pan,
      ckycNumber: raw.kyc.ckyc_number ?? raw.kyc.ckycNumber,
      kycStatus: raw.kyc.kyc_status ?? raw.kyc.kycStatus,
      verifiedAt: raw.kyc.verified_at ?? raw.kyc.verifiedAt,
    } : undefined,
    creditReport: raw.credit_report ?? raw.creditReport ? {
      bureau: (raw.credit_report ?? raw.creditReport).bureau,
      score: (raw.credit_report ?? raw.creditReport).score,
      scoreCategory: (raw.credit_report ?? raw.creditReport).score_category ?? (raw.credit_report ?? raw.creditReport).scoreCategory,
      activeLoans: (raw.credit_report ?? raw.creditReport).active_loans ?? (raw.credit_report ?? raw.creditReport).activeLoans,
      overdueAccounts: (raw.credit_report ?? raw.creditReport).overdue_accounts ?? (raw.credit_report ?? raw.creditReport).overdueAccounts,
      totalOutstanding: (raw.credit_report ?? raw.creditReport).total_outstanding ?? (raw.credit_report ?? raw.creditReport).totalOutstanding,
      enquiriesLast6Months: (raw.credit_report ?? raw.creditReport).enquiries_last_6_months ?? (raw.credit_report ?? raw.creditReport).enquiriesLast6Months,
      oldestAccountAge: (raw.credit_report ?? raw.creditReport).oldest_account_age ?? (raw.credit_report ?? raw.creditReport).oldestAccountAge,
      reportDate: (raw.credit_report ?? raw.creditReport).report_date ?? (raw.credit_report ?? raw.creditReport).reportDate,
    } : undefined,
    incomeVerification: raw.income_verification ?? raw.incomeVerification ? (() => {
      const iv = raw.income_verification ?? raw.incomeVerification;
      return {
        employment: {
          type: iv.employment?.type,
          employer: iv.employment?.employer,
          designation: iv.employment?.designation,
          monthlyIncome: iv.employment?.monthly_income ?? iv.employment?.monthlyIncome,
          yearsOfExperience: iv.employment?.years_of_experience ?? iv.employment?.yearsOfExperience,
          industryType: iv.employment?.industry_type ?? iv.employment?.industryType,
        },
        annualIncome: iv.annual_income ?? iv.annualIncome,
        itrFiled: iv.itr_filed ?? iv.itrFiled,
        itrYears: iv.itr_years ?? iv.itrYears,
        bankStatementMonths: iv.bank_statement_months ?? iv.bankStatementMonths,
        averageMonthlyBalance: iv.average_monthly_balance ?? iv.averageMonthlyBalance,
        verificationStatus: iv.verification_status ?? iv.verificationStatus,
      };
    })() : undefined,
    collateral: raw.collateral ? {
      type: raw.collateral.type,
      description: raw.collateral.description,
      estimatedValue: raw.collateral.estimated_value ?? raw.collateral.estimatedValue,
      ltvRatio: raw.collateral.ltv_ratio ?? raw.collateral.ltvRatio,
      cersaiCheck: raw.collateral.cersai_check ?? raw.collateral.cersaiCheck,
      valuationDate: raw.collateral.valuation_date ?? raw.collateral.valuationDate,
    } : undefined,
    eligibility: raw.eligibility ? {
      eligible: raw.eligibility.eligible,
      maxLoanAmount: raw.eligibility.max_loan_amount ?? raw.eligibility.maxLoanAmount,
      recommendedAmount: raw.eligibility.recommended_amount ?? raw.eligibility.recommendedAmount,
      interestRate: raw.eligibility.interest_rate ?? raw.eligibility.interestRate,
      maxTenureMonths: raw.eligibility.max_tenure_months ?? raw.eligibility.maxTenureMonths,
      emi: raw.eligibility.emi,
      foir: raw.eligibility.foir,
      reasons: raw.eligibility.reasons ?? [],
    } : undefined,
    underwriting: raw.underwriting ? {
      decision: raw.underwriting.decision,
      riskCategory: raw.underwriting.risk_category ?? raw.underwriting.riskCategory,
      riskScore: raw.underwriting.risk_score ?? raw.underwriting.riskScore,
      conditions: raw.underwriting.conditions ?? [],
      approvedAmount: raw.underwriting.approved_amount ?? raw.underwriting.approvedAmount,
      approvedRate: raw.underwriting.approved_rate ?? raw.underwriting.approvedRate,
      approvedTenure: raw.underwriting.approved_tenure ?? raw.underwriting.approvedTenure,
      remarks: raw.underwriting.remarks ?? '',
      decidedAt: raw.underwriting.decided_at ?? raw.underwriting.decidedAt,
    } : undefined,
    agentActivities: (raw.agent_activities ?? raw.agentActivities ?? []).map((a: Record<string, unknown>) => ({
      id: a.id,
      agentType: a.agent_type ?? a.agentType,
      agentName: a.agent_name ?? a.agentName,
      action: a.action,
      detail: a.detail,
      status: a.status,
      timestamp: a.timestamp,
      durationMs: a.duration_ms ?? a.durationMs,
    })),
    chatHistory: (raw.chat_history ?? raw.chatHistory ?? []).map((m: Record<string, unknown>) => ({
      id: m.id,
      role: m.role,
      agentType: m.agent_type ?? m.agentType,
      content: m.content,
      timestamp: m.timestamp,
      metadata: m.metadata,
    })),
    createdAt: raw.created_at ?? raw.createdAt ?? '',
    updatedAt: raw.updated_at ?? raw.updatedAt ?? '',
  };
}

/* ────────────────── REST endpoints ────────────────── */

export async function healthCheck(): Promise<{ status: string }> {
  return fetchJSON('/health');
}

export async function listApplications(): Promise<LoanApplication[]> {
  const raw = await fetchJSON<unknown[]>('/applications');
  return raw.map(mapApplication);
}

export async function getApplication(id: string): Promise<LoanApplication> {
  const raw = await fetchJSON<unknown>(`/applications/${id}`);
  return mapApplication(raw);
}

export interface SubmitRequest {
  loan_type: LoanType;
  requested_amount: number;
  requested_tenure_months: number;
  purpose: string;
  applicant: {
    full_name: string;
    email: string;
    phone: string;
    date_of_birth?: string;
    gender?: string;
    address?: string;
    city?: string;
    state?: string;
    pincode?: string;
    employment_type?: string;
    annual_income?: number;
  };
}

export async function submitApplication(
  req: SubmitRequest,
): Promise<{ id: string; application_number: string }> {
  return fetchJSON('/applications', {
    method: 'POST',
    body: JSON.stringify(req),
  });
}

export async function officerOverride(
  appId: string,
  newStatus: ApplicationStatus,
  remarks: string,
): Promise<LoanApplication> {
  const raw = await fetchJSON<unknown>(`/applications/${appId}/override`, {
    method: 'POST',
    body: JSON.stringify({ new_status: newStatus, remarks }),
  });
  return mapApplication(raw);
}

export async function getDashboardStats(): Promise<DashboardStats> {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const raw: any = await fetchJSON('/dashboard/stats');
  return {
    totalApplications: raw.total_applications ?? raw.totalApplications,
    pendingReview: raw.pending_review ?? raw.pendingReview,
    approved: raw.approved,
    rejected: raw.rejected,
    disbursed: raw.disbursed,
    totalDisbursedAmount: raw.total_disbursed_amount ?? raw.totalDisbursedAmount,
    averageProcessingDays: raw.average_processing_days ?? raw.averageProcessingDays,
    pendingApproval: raw.pending_approval ?? raw.pendingApproval ?? 0,
  };
}

export async function getApprovalConfig(): Promise<ApprovalConfig> {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const raw: any = await fetchJSON('/approval-config');
  return {
    requireApprovalHighRisk: raw.require_approval_high_risk ?? raw.requireApprovalHighRisk ?? false,
    amountThresholdEnabled: raw.amount_threshold_enabled ?? raw.amountThresholdEnabled ?? false,
    amountThreshold: raw.amount_threshold ?? raw.amountThreshold ?? 1000000,
  };
}

export async function updateApprovalConfig(config: ApprovalConfig): Promise<ApprovalConfig> {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const raw: any = await fetchJSON('/approval-config', {
    method: 'PUT',
    body: JSON.stringify({
      require_approval_high_risk: config.requireApprovalHighRisk,
      amount_threshold_enabled: config.amountThresholdEnabled,
      amount_threshold: config.amountThreshold,
    }),
  });
  return {
    requireApprovalHighRisk: raw.require_approval_high_risk ?? raw.requireApprovalHighRisk ?? false,
    amountThresholdEnabled: raw.amount_threshold_enabled ?? raw.amountThresholdEnabled ?? false,
    amountThreshold: raw.amount_threshold ?? raw.amountThreshold ?? 1000000,
  };
}

export async function resetDatabase(): Promise<{ status: string; message: string }> {
  return fetchJSON('/reset-database', { method: 'POST' });
}

/* ────────────────── document extraction ────────────────── */

export async function extractDocuments(
  aadhaarPdf: File,
  form16Pdf: File,
): Promise<ExtractedDocumentData> {
  const formData = new FormData();
  formData.append('aadhaar_pdf', aadhaarPdf);
  formData.append('form16_pdf', form16Pdf);

  const res = await fetch(`${API_BASE}/extract-documents`, {
    method: 'POST',
    body: formData,
  });

  if (!res.ok) {
    const body = await res.text();
    let detail = `API ${res.status}: ${body}`;
    try {
      const parsed = JSON.parse(body);
      if (parsed.detail) detail = parsed.detail;
    } catch { /* use raw body */ }
    throw new Error(detail);
  }

  const raw = await res.json();
  return {
    fullName: raw.full_name ?? raw.fullName ?? '',
    dateOfBirth: raw.date_of_birth ?? raw.dateOfBirth ?? '',
    gender: raw.gender ?? '',
    address: raw.address ?? '',
    city: raw.city ?? '',
    state: raw.state ?? '',
    pincode: raw.pincode ?? '',
    aadhaarNumber: raw.aadhaar_number ?? raw.aadhaarNumber ?? '',
    panNumber: raw.pan_number ?? raw.panNumber ?? '',
    employer: raw.employer ?? '',
    annualIncome: raw.annual_income ?? raw.annualIncome ?? 0,
    employmentType: raw.employment_type ?? raw.employmentType ?? 'salaried',
  };
}

/* ────────────────── SSE streaming ────────────────── */

export interface PipelineCallbacks {
  onActivity: (activity: AgentActivity) => void;
  onChat: (message: ChatMessage) => void;
  onStageChange: (stage: string, status: string) => void;
  onComplete: (application: LoanApplication) => void;
  onError: (error: string) => void;
}

/**
 * Connect to the SSE endpoint that streams the agent pipeline.
 * Returns a close function to abort the connection.
 */
export function streamPipeline(
  appId: string,
  callbacks: PipelineCallbacks,
): () => void {
  const es = new EventSource(`${API_BASE}/applications/${appId}/process`);

  es.addEventListener('activity', (e: MessageEvent) => {
    try {
      callbacks.onActivity(JSON.parse(e.data));
    } catch { /* ignore parse errors */ }
  });

  es.addEventListener('chat', (e: MessageEvent) => {
    try {
      callbacks.onChat(JSON.parse(e.data));
    } catch { /* ignore */ }
  });

  es.addEventListener('stage_change', (e: MessageEvent) => {
    try {
      const d = JSON.parse(e.data);
      callbacks.onStageChange(d.stage, d.status);
    } catch { /* ignore */ }
  });

  es.addEventListener('complete', (e: MessageEvent) => {
    try {
      callbacks.onComplete(JSON.parse(e.data));
    } catch { /* ignore */ }
    es.close();
  });

  let errorCount = 0;
  es.addEventListener('error', () => {
    // EventSource fires error on stream end AND on transient issues.
    // Allow a few auto-reconnect attempts before giving up — the browser
    // will retry automatically if we don't call close().
    if (es.readyState === EventSource.CLOSED) {
      return; // stream ended normally
    }
    errorCount++;
    if (errorCount >= 3) {
      callbacks.onError('Lost connection to agent pipeline');
      es.close();
    }
  });

  return () => es.close();
}
