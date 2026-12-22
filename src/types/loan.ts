// ============================================================
// Loan Origination Types for Indian Banking
// ============================================================

/** Supported loan product types */
export type LoanType = 'home' | 'personal' | 'business' | 'vehicle' | 'education' | 'gold';

/** Loan application lifecycle stages */
export type LoanStage =
  | 'lead_capture'
  | 'kyc_verification'
  | 'credit_check'
  | 'income_verification'
  | 'collateral_valuation'
  | 'underwriting'
  | 'sanction'
  | 'disbursement';

/** Overall application status */
export type ApplicationStatus =
  | 'draft'
  | 'submitted'
  | 'in_review'
  | 'kyc_pending'
  | 'credit_check_pending'
  | 'underwriting'
  | 'pending_approval'
  | 'approved'
  | 'sanctioned'
  | 'rejected'
  | 'disbursed';

/** Risk classification per RBI norms */
export type RiskCategory = 'low' | 'medium' | 'high' | 'very_high';

/** Agent types in the orchestration */
export type AgentType =
  | 'orchestrator'
  | 'intake'
  | 'kyc'
  | 'credit'
  | 'underwriting'
  | 'document_gen';

// ---- Identity & KYC ----

export interface AadhaarInfo {
  number: string;          // masked: XXXX-XXXX-1234
  name: string;
  dob: string;
  address: string;
  verified: boolean;
}

export interface PANInfo {
  number: string;          // e.g. ABCDE1234F
  name: string;
  verified: boolean;
}

export interface KYCResult {
  aadhaar: AadhaarInfo;
  pan: PANInfo;
  ckycNumber?: string;
  kycStatus: 'pending' | 'verified' | 'failed';
  verifiedAt?: string;
}

// ---- Credit Bureau ----

export interface CreditBureauReport {
  bureau: 'CIBIL' | 'Experian' | 'CRIF';
  score: number;           // 300–900
  scoreCategory: 'excellent' | 'good' | 'fair' | 'poor';
  activeLoans: number;
  overdueAccounts: number;
  totalOutstanding: number; // INR
  enquiriesLast6Months: number;
  oldestAccountAge: number; // months
  reportDate: string;
}

// ---- Income & Employment ----

export interface EmploymentInfo {
  type: 'salaried' | 'self_employed' | 'business';
  employer?: string;
  designation?: string;
  monthlyIncome: number;   // INR
  yearsOfExperience: number;
  industryType: string;
}

export interface IncomeVerification {
  employment: EmploymentInfo;
  annualIncome: number;
  itrFiled: boolean;
  itrYears: number;
  bankStatementMonths: number;
  averageMonthlyBalance: number;
  verificationStatus: 'pending' | 'verified' | 'discrepancy';
}

// ---- Collateral (for secured loans) ----

export interface CollateralInfo {
  type: 'property' | 'vehicle' | 'gold' | 'fixed_deposit' | 'none';
  description: string;
  estimatedValue: number;  // INR
  ltvRatio: number;        // Loan-to-Value ratio
  cersaiCheck?: boolean;
  valuationDate?: string;
}

// ---- Eligibility & EMI ----

export interface EligibilityResult {
  eligible: boolean;
  maxLoanAmount: number;   // INR
  recommendedAmount: number;
  interestRate: number;     // % p.a.
  maxTenureMonths: number;
  emi: number;              // INR
  foir: number;             // Fixed Obligation to Income Ratio
  reasons: string[];
}

// ---- Underwriting ----

export interface UnderwritingDecision {
  decision: 'approve' | 'reject' | 'refer';
  riskCategory: RiskCategory;
  riskScore: number;       // 0–100
  conditions: string[];
  approvedAmount?: number;
  approvedRate?: number;
  approvedTenure?: number;
  remarks: string;
  decidedAt: string;
}

// ---- Agent Activity ----

export interface AgentActivity {
  id: string;
  agentType: AgentType;
  agentName: string;
  action: string;
  detail: string;
  status: 'running' | 'completed' | 'failed' | 'waiting';
  timestamp: string;
  durationMs?: number;
}

// ---- Chat & Conversation ----

export interface ChatMessage {
  id: string;
  role: 'customer' | 'agent' | 'system';
  agentType?: AgentType;
  content: string;
  timestamp: string;
  metadata?: Record<string, unknown>;
}

// ---- Main Application ----

export type EmploymentType = 'salaried' | 'business';

export interface ApplicantInfo {
  fullName: string;
  email: string;
  phone: string;
  dateOfBirth: string;
  gender: 'male' | 'female' | 'other';
  address: string;
  city: string;
  state: string;
  pincode: string;
  employmentType: EmploymentType;
  annualIncome: number;
}

export interface LoanApplication {
  id: string;
  applicationNumber: string; // e.g. LF-2026-00001
  loanType: LoanType;
  requestedAmount: number;
  requestedTenureMonths: number;
  purpose: string;

  applicant: ApplicantInfo;

  currentStage: LoanStage;
  status: ApplicationStatus;

  // Verification results (populated by agents)
  kyc?: KYCResult;
  creditReport?: CreditBureauReport;
  incomeVerification?: IncomeVerification;
  collateral?: CollateralInfo;
  eligibility?: EligibilityResult;
  underwriting?: UnderwritingDecision;

  // Agent interaction log
  agentActivities: AgentActivity[];
  chatHistory: ChatMessage[];

  createdAt: string;
  updatedAt: string;
}

// ---- Portal Types ----

export type PortalMode = 'customer' | 'officer';

export interface OfficerAction {
  type: 'approve' | 'reject' | 'request_info' | 'override';
  applicationId: string;
  remarks: string;
  timestamp: string;
}

// ---- Dashboard Stats ----

export interface DashboardStats {
  totalApplications: number;
  pendingReview: number;
  approved: number;
  rejected: number;
  disbursed: number;
  totalDisbursedAmount: number;
  averageProcessingDays: number;
  pendingApproval: number;
}

export interface ApprovalConfig {
  requireApprovalHighRisk: boolean;
  amountThresholdEnabled: boolean;
  amountThreshold: number;
}

// ---- Document Extraction ----

export interface ExtractedDocumentData {
  fullName: string;
  dateOfBirth: string;
  gender: string;
  address: string;
  city: string;
  state: string;
  pincode: string;
  aadhaarNumber: string;
  panNumber: string;
  employer: string;
  annualIncome: number;
  employmentType: string;
}

// ---- Helpers ----

export const LOAN_TYPE_LABELS: Record<LoanType, string> = {
  home: 'Home Loan',
  personal: 'Personal Loan',
  business: 'Business / MSME Loan',
  vehicle: 'Vehicle Loan',
  education: 'Education Loan',
  gold: 'Gold Loan',
};

export const STAGE_LABELS: Record<LoanStage, string> = {
  lead_capture: 'Lead Capture',
  kyc_verification: 'KYC Verification',
  credit_check: 'Credit Check',
  income_verification: 'Income Verification',
  collateral_valuation: 'Collateral Valuation',
  underwriting: 'Underwriting',
  sanction: 'Sanction',
  disbursement: 'Disbursement',
};

export const STATUS_LABELS: Record<ApplicationStatus, string> = {
  draft: 'Draft',
  submitted: 'Submitted',
  in_review: 'In Review',
  kyc_pending: 'KYC Pending',
  credit_check_pending: 'Credit Check Pending',
  underwriting: 'Underwriting',
  pending_approval: 'Pending Approval',
  approved: 'Approved',
  sanctioned: 'Sanctioned',
  rejected: 'Rejected',
  disbursed: 'Disbursed',
};
