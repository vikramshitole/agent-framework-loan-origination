import type { ApplicationStatus, LoanStage, AgentType } from '@/types/loan';
import { STATUS_LABELS, STAGE_LABELS } from '@/types/loan';

/* ---------- Status Badge ---------- */

const statusColors: Record<ApplicationStatus, string> = {
  draft: 'bg-gray-100 text-gray-700',
  submitted: 'bg-blue-100 text-blue-700',
  in_review: 'bg-yellow-100 text-yellow-800',
  kyc_pending: 'bg-orange-100 text-orange-700',
  credit_check_pending: 'bg-purple-100 text-purple-700',
  underwriting: 'bg-indigo-100 text-indigo-700',
  pending_approval: 'bg-amber-100 text-amber-800',
  approved: 'bg-green-100 text-green-700',
  sanctioned: 'bg-emerald-100 text-emerald-800',
  rejected: 'bg-red-100 text-red-700',
  disbursed: 'bg-teal-100 text-teal-800',
};

export function StatusBadge({ status }: { status: ApplicationStatus }) {
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${statusColors[status]}`}>
      {STATUS_LABELS[status]}
    </span>
  );
}

/* ---------- Stage Badge ---------- */

const stageColors: Record<LoanStage, string> = {
  lead_capture: 'bg-slate-100 text-slate-700',
  kyc_verification: 'bg-orange-100 text-orange-700',
  credit_check: 'bg-purple-100 text-purple-700',
  income_verification: 'bg-cyan-100 text-cyan-700',
  collateral_valuation: 'bg-amber-100 text-amber-700',
  underwriting: 'bg-indigo-100 text-indigo-700',
  sanction: 'bg-green-100 text-green-700',
  disbursement: 'bg-teal-100 text-teal-700',
};

export function StageBadge({ stage }: { stage: LoanStage }) {
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${stageColors[stage]}`}>
      {STAGE_LABELS[stage]}
    </span>
  );
}

/* ---------- Agent Icon ---------- */

const agentEmoji: Record<AgentType, string> = {
  orchestrator: '🤖',
  intake: '📋',
  kyc: '🪪',
  credit: '📊',
  underwriting: '⚖️',
  document_gen: '📄',
};

export function AgentIcon({ agentType }: { agentType: AgentType }) {
  return <span className="text-base" role="img" aria-label={agentType}>{agentEmoji[agentType]}</span>;
}

/* ---------- INR Format ---------- */

export function formatINR(amount: number): string {
  return `₹${amount.toLocaleString('en-IN')}`;
}

/* ---------- Stage Progress ---------- */

const ORDERED_STAGES: LoanStage[] = [
  'lead_capture',
  'kyc_verification',
  'credit_check',
  'income_verification',
  'collateral_valuation',
  'underwriting',
  'sanction',
  'disbursement',
];

export function StageProgressBar({ currentStage, status }: { currentStage: LoanStage; status: ApplicationStatus }) {
  const currentIdx = ORDERED_STAGES.indexOf(currentStage);
  const isRejected = status === 'rejected';
  const isPendingApproval = status === 'pending_approval';

  return (
    <div className="w-full">
      <div className="flex items-center justify-between mb-1">
        {ORDERED_STAGES.map((stage, idx) => {
          const done = idx < currentIdx || status === 'disbursed';
          const active = idx === currentIdx && !isRejected && !isPendingApproval;
          const rejected = idx === currentIdx && isRejected;
          const pendingApproval = idx === currentIdx && isPendingApproval;

          return (
            <div key={stage} className="flex flex-col items-center flex-1">
              <div
                className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold
                  ${done ? 'bg-green-500 text-white' : ''}
                  ${active ? 'bg-blue-500 text-white ring-2 ring-blue-300' : ''}
                  ${rejected ? 'bg-red-500 text-white' : ''}
                  ${pendingApproval ? 'bg-amber-500 text-white ring-2 ring-amber-300' : ''}
                  ${!done && !active && !rejected && !pendingApproval ? 'bg-gray-200 text-gray-500' : ''}
                `}
              >
                {done ? '✓' : rejected ? '✗' : pendingApproval ? '⏸' : idx + 1}
              </div>
              <span className="text-[10px] mt-1 text-center leading-tight text-muted-foreground hidden sm:block">
                {STAGE_LABELS[stage]}
              </span>
            </div>
          );
        })}
      </div>
      {/* connector lines */}
      <div className="flex items-center px-3 -mt-[42px] sm:-mt-[52px] mb-6 sm:mb-8">
        {ORDERED_STAGES.slice(0, -1).map((stage, idx) => {
          const done = idx < currentIdx || status === 'disbursed';
          return (
            <div
              key={stage}
              className={`flex-1 h-0.5 mx-0.5 ${done ? 'bg-green-400' : 'bg-gray-200'}`}
            />
          );
        })}
      </div>
    </div>
  );
}
