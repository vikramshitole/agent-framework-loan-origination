import { useState, useEffect, useCallback, useRef } from 'react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Progress } from '@/components/ui/progress';
import { Textarea } from '@/components/ui/textarea';
import { Input } from '@/components/ui/input';
import { StatusBadge, StageBadge, StageProgressBar, AgentIcon, formatINR } from '@/components/shared/LoanComponents';
import { officerOverride, getApprovalConfig, updateApprovalConfig, streamPipeline, mapApplication } from '@/services/api';
import { toast } from 'sonner';
import type { LoanApplication, DashboardStats, AgentActivity, ChatMessage, ApplicationStatus, ApprovalConfig } from '@/types/loan';
import { LOAN_TYPE_LABELS } from '@/types/loan';

interface OfficerPortalProps {
  applications: LoanApplication[];
  onApplicationsChange: (apps: LoanApplication[]) => void;
  onRefresh: () => Promise<void>;
}

export function OfficerPortal({ applications, onApplicationsChange, onRefresh }: OfficerPortalProps) {
  const [selectedApp, setSelectedApp] = useState<LoanApplication | null>(null);
  const [officerRemarks, setOfficerRemarks] = useState('');
  const [approvalConfig, setApprovalConfig] = useState<ApprovalConfig>({
    requireApprovalHighRisk: false,
    amountThresholdEnabled: false,
    amountThreshold: 1000000,
  });
  const [isResuming, setIsResuming] = useState(false);
  const closeStreamRef = useRef<(() => void) | null>(null);
  const applicationsRef = useRef(applications);

  // Refresh from SQLite when officer portal mounts
  useEffect(() => {
    onRefresh();
  }, [onRefresh]);

  // Load approval config on mount
  useEffect(() => {
    getApprovalConfig().then(setApprovalConfig).catch(() => {});
  }, []);

  useEffect(() => {
    applicationsRef.current = applications;
  }, [applications]);

  // cleanup SSE on unmount
  useEffect(() => {
    return () => { closeStreamRef.current?.(); };
  }, []);

  // Keep selectedApp in sync when applications prop updates
  useEffect(() => {
    if (selectedApp && !isResuming) {
      const updated = applications.find(a => a.id === selectedApp.id);
      if (updated && (updated.status !== selectedApp.status || updated.currentStage !== selectedApp.currentStage)) {
        setSelectedApp(updated);
      }
    }
  }, [applications]);

  const handleConfigChange = useCallback(async (patch: Partial<ApprovalConfig>) => {
    const updated = { ...approvalConfig, ...patch };
    setApprovalConfig(updated);
    try {
      await updateApprovalConfig(updated);
    } catch {
      toast.error('Failed to save config. Is the backend running?');
    }
  }, [approvalConfig]);

  const patchApplication = useCallback((appId: string, patch: Partial<LoanApplication>) => {
    const nextApps = applicationsRef.current.map(app => (
      app.id === appId ? { ...app, ...patch } : app
    ));
    applicationsRef.current = nextApps;
    onApplicationsChange(nextApps);
  }, [onApplicationsChange]);

  const replaceApplication = useCallback((nextApp: LoanApplication) => {
    const nextApps = applicationsRef.current.map(app => (
      app.id === nextApp.id ? nextApp : app
    ));
    applicationsRef.current = nextApps;
    onApplicationsChange(nextApps);
  }, [onApplicationsChange]);

  // Sort: pending_approval first, then by date
  const sortedApplications = [...applications].sort((a, b) => {
    if (a.status === 'pending_approval' && b.status !== 'pending_approval') return -1;
    if (a.status !== 'pending_approval' && b.status === 'pending_approval') return 1;
    return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime();
  });

  const stats: DashboardStats = {
    totalApplications: applications.length,
    pendingReview: applications.filter(a => ['submitted', 'in_review', 'kyc_pending', 'credit_check_pending', 'underwriting'].includes(a.status)).length,
    approved: applications.filter(a => a.status === 'approved' || a.status === 'sanctioned').length,
    rejected: applications.filter(a => a.status === 'rejected').length,
    disbursed: applications.filter(a => a.status === 'disbursed').length,
    totalDisbursedAmount: applications
      .filter(a => a.status === 'disbursed' || a.status === 'sanctioned')
      .reduce((sum, a) => sum + (a.underwriting?.approvedAmount ?? a.requestedAmount), 0),
    averageProcessingDays: 2,
    pendingApproval: applications.filter(a => a.status === 'pending_approval').length,
  };

  const handleOverrideDecision = useCallback(async (appId: string, newStatus: ApplicationStatus) => {
    try {
      const overriddenApp = await officerOverride(appId, newStatus, officerRemarks);
      replaceApplication(overriddenApp);
      setOfficerRemarks('');
      setSelectedApp(overriddenApp);

      if (newStatus === 'approved') {
        toast.success('Application approved. Resuming pipeline for sanction...');
        // Resume pipeline from sanction stage
        setIsResuming(true);
        closeStreamRef.current = streamPipeline(appId, {
          onActivity: (act) => {
            setSelectedApp(prev => prev ? {
              ...prev,
              agentActivities: [...prev.agentActivities.filter(a => a.id !== act.id), act],
            } : prev);
          },
          onChat: () => {},
          onStageChange: (stage, status) => {
            patchApplication(appId, {
              currentStage: stage as LoanApplication['currentStage'],
              status: status as ApplicationStatus,
            });
            setSelectedApp(prev => prev ? {
              ...prev,
              currentStage: stage as LoanApplication['currentStage'],
              status: status as ApplicationStatus,
            } : prev);
          },
          onComplete: (finalApp) => {
            const mapped = mapApplication(finalApp);
            replaceApplication(mapped);
            setSelectedApp(mapped);
            setIsResuming(false);
            onRefresh();
            toast.success('Sanction & disbursement complete!');
          },
          onError: () => {
            setIsResuming(false);
            toast.error('Pipeline connection lost during resumption.');
            onRefresh();
          },
        });
      } else {
        toast.success('Application rejected by officer');
        await onRefresh();
      }
    } catch (err) {
      console.error('Override error:', err);
      toast.error('Failed to override. Is the Python backend running?');
    }
  }, [officerRemarks, patchApplication, replaceApplication, onRefresh]);

  return (
    <div className="space-y-6">
      {/* Approval Config */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Approval Gate Settings</CardTitle>
          <CardDescription>Configure when officer approval is required before sanction</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-6">
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={approvalConfig.requireApprovalHighRisk}
                onChange={e => handleConfigChange({ requireApprovalHighRisk: e.target.checked })}
                className="w-4 h-4 accent-amber-600"
              />
              <span className="text-sm">Require approval for high-risk applications</span>
            </label>
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={approvalConfig.amountThresholdEnabled}
                  onChange={e => handleConfigChange({ amountThresholdEnabled: e.target.checked })}
                  className="w-4 h-4 accent-amber-600"
                />
                <span className="text-sm">Require approval above</span>
              </label>
              <Input
                type="number"
                value={approvalConfig.amountThreshold}
                onChange={e => handleConfigChange({ amountThreshold: Number(e.target.value) })}
                disabled={!approvalConfig.amountThresholdEnabled}
                className="w-36 h-8 text-sm"
                min={0}
              />
              <span className="text-xs text-muted-foreground">({formatINR(approvalConfig.amountThreshold)})</span>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Dashboard Stats */}
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-4">
        <StatCard label="Total Applications" value={stats.totalApplications} color="bg-blue-50" />
        <StatCard label="Pending Review" value={stats.pendingReview} color="bg-yellow-50" />
        <StatCard label="Pending Approval" value={stats.pendingApproval} color="bg-amber-50" />
        <StatCard label="Approved" value={stats.approved} color="bg-green-50" />
        <StatCard label="Rejected" value={stats.rejected} color="bg-red-50" />
        <StatCard label="Disbursed" value={stats.disbursed} color="bg-teal-50" />
        <StatCard label="Disbursed Amount" value={formatINR(stats.totalDisbursedAmount)} color="bg-emerald-50" isText />
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        {/* Application List */}
        <div className="lg:col-span-1">
          <Card className="h-full">
            <CardHeader>
              <CardTitle className="text-base">📋 Applications Queue</CardTitle>
              <CardDescription>{applications.length} total applications</CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <ScrollArea className="h-[600px]">
                <div className="space-y-1 px-4 pb-4">
                  {applications.length === 0 ? (
                    <p className="text-sm text-muted-foreground py-4 text-center">No applications yet</p>
                  ) : (
                    sortedApplications
                      .map(app => (
                        <div
                          key={app.id}
                          onClick={() => setSelectedApp(app)}
                          className={`p-3 rounded-lg cursor-pointer transition-colors
                            ${selectedApp?.id === app.id ? 'bg-primary/10 border border-primary/20' : ''}
                            ${selectedApp?.id !== app.id && app.status === 'pending_approval' ? 'bg-amber-50 border border-amber-200 hover:bg-amber-100' : ''}
                            ${selectedApp?.id !== app.id && app.status !== 'pending_approval' ? 'hover:bg-muted/50' : ''}
                          `}
                        >
                          <div className="flex items-center justify-between mb-1">
                            <span className="font-medium text-sm">{app.applicationNumber}</span>
                            <StatusBadge status={app.status} />
                          </div>
                          <p className="text-xs text-muted-foreground">
                            {app.applicant.fullName} — {LOAN_TYPE_LABELS[app.loanType]}
                          </p>
                          <p className="text-xs text-muted-foreground">
                            {formatINR(app.requestedAmount)} · {new Date(app.createdAt).toLocaleDateString('en-IN')}
                          </p>
                        </div>
                      ))
                  )}
                </div>
              </ScrollArea>
            </CardContent>
          </Card>
        </div>

        {/* Application Detail */}
        <div className="lg:col-span-2">
          {selectedApp ? (
            <ApplicationDetail
              app={selectedApp}
              officerRemarks={officerRemarks}
              onRemarksChange={setOfficerRemarks}
              onOverride={handleOverrideDecision}
              isResuming={isResuming}
            />
          ) : (
            <Card className="h-full flex items-center justify-center">
              <CardContent className="py-12 text-center text-muted-foreground">
                <p className="text-lg">Select an application to review</p>
                <p className="text-sm mt-1">Click on an application from the queue</p>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

/* ---------- Stat Card ---------- */

function StatCard({ label, value, color, isText }: { label: string; value: number | string; color: string; isText?: boolean }) {
  return (
    <Card className={color}>
      <CardContent className="pt-4 pb-3 px-4">
        <p className="text-xs text-muted-foreground">{label}</p>
        <p className={`font-bold mt-1 ${isText ? 'text-sm' : 'text-2xl'}`}>{typeof value === 'number' ? value : value}</p>
      </CardContent>
    </Card>
  );
}

/* ---------- Application Detail ---------- */

function ApplicationDetail({
  app,
  officerRemarks,
  onRemarksChange,
  onOverride,
  isResuming,
}: {
  app: LoanApplication;
  officerRemarks: string;
  onRemarksChange: (v: string) => void;
  onOverride: (id: string, status: ApplicationStatus) => void;
  isResuming: boolean;
}) {
  return (
    <div className="space-y-4">
      {/* Header */}
      <Card>
        <CardContent className="pt-6">
          <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
            <div>
              <h3 className="text-lg font-semibold">{app.applicationNumber}</h3>
              <p className="text-sm text-muted-foreground">
                {app.applicant.fullName} — {LOAN_TYPE_LABELS[app.loanType]} — {formatINR(app.requestedAmount)}
              </p>
            </div>
            <div className="flex gap-2">
              <StatusBadge status={app.status} />
              <StageBadge stage={app.currentStage} />
            </div>
          </div>
          <StageProgressBar currentStage={app.currentStage} status={app.status} />
        </CardContent>
      </Card>

      <Tabs defaultValue="details">
        <TabsList className={`w-full grid ${['approved', 'sanctioned', 'rejected', 'disbursed'].includes(app.status) ? 'grid-cols-4' : 'grid-cols-5'}`}>
          <TabsTrigger value="details">Details</TabsTrigger>
          <TabsTrigger value="verification">Verification</TabsTrigger>
          <TabsTrigger value="agents">Agent Log</TabsTrigger>
          <TabsTrigger value="communication">Communication</TabsTrigger>
          {!['approved', 'sanctioned', 'rejected', 'disbursed'].includes(app.status) && <TabsTrigger value="actions">Actions</TabsTrigger>}
        </TabsList>

        {/* Details */}
        <TabsContent value="details">
          <div className="grid md:grid-cols-2 gap-4">
            <Card>
              <CardHeader><CardTitle className="text-sm">Applicant</CardTitle></CardHeader>
              <CardContent className="text-sm space-y-1">
                <Detail label="Name" value={app.applicant.fullName} />
                <Detail label="Email" value={app.applicant.email} />
                <Detail label="Phone" value={app.applicant.phone} />
                <Detail label="DOB" value={app.applicant.dateOfBirth} />
                <Detail label="Employment" value={app.applicant.employmentType === 'business' ? 'Business / Self-Employed' : 'Salaried'} />
                <Detail label="Annual Income" value={formatINR(app.applicant.annualIncome)} />
                <Detail label="Address" value={`${app.applicant.address}, ${app.applicant.city}, ${app.applicant.state} - ${app.applicant.pincode}`} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle className="text-sm">Loan Details</CardTitle></CardHeader>
              <CardContent className="text-sm space-y-1">
                <Detail label="Type" value={LOAN_TYPE_LABELS[app.loanType]} />
                <Detail label="Amount" value={formatINR(app.requestedAmount)} />
                <Detail label="Tenure" value={`${app.requestedTenureMonths} months`} />
                <Detail label="Purpose" value={app.purpose} />
                <Detail label="Applied" value={new Date(app.createdAt).toLocaleString('en-IN')} />
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        {/* Verification Results */}
        <TabsContent value="verification">
          <div className="grid md:grid-cols-2 gap-4">
            {/* KYC */}
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">🪪 KYC Verification</CardTitle>
              </CardHeader>
              <CardContent className="text-sm space-y-1">
                {app.kyc ? (
                  <>
                    <Detail label="Status" value={app.kyc.kycStatus} />
                    <Detail label="Aadhaar" value={app.kyc.aadhaar.number} />
                    <Detail label="PAN" value={app.kyc.pan.number} />
                    <Detail label="CKYC" value={app.kyc.ckycNumber ?? 'N/A'} />
                  </>
                ) : <p className="text-muted-foreground">Not completed</p>}
              </CardContent>
            </Card>

            {/* Credit */}
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">📊 Credit Report</CardTitle>
              </CardHeader>
              <CardContent className="text-sm space-y-1">
                {app.creditReport ? (
                  <>
                    <Detail label="Bureau" value={app.creditReport.bureau} />
                    <Detail label="Score" value={`${app.creditReport.score} (${app.creditReport.scoreCategory})`} />
                    <div className="pt-2">
                      <Progress value={(app.creditReport.score - 300) / 6} className="h-2" />
                      <p className="text-xs text-muted-foreground mt-1">300 — 900 range</p>
                    </div>
                    <Detail label="Active Loans" value={String(app.creditReport.activeLoans)} />
                    <Detail label="Overdue" value={String(app.creditReport.overdueAccounts)} />
                    <Detail label="Outstanding" value={formatINR(app.creditReport.totalOutstanding)} />
                  </>
                ) : <p className="text-muted-foreground">Not completed</p>}
              </CardContent>
            </Card>

            {/* Income */}
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">💰 Income Verification</CardTitle>
              </CardHeader>
              <CardContent className="text-sm space-y-1">
                {app.incomeVerification ? (
                  <>
                    <Detail label="Employment" value={`${app.incomeVerification.employment.type} — ${app.incomeVerification.employment.employer}`} />
                    <Detail label="Monthly Income" value={formatINR(app.incomeVerification.employment.monthlyIncome)} />
                    <Detail label="Annual Income" value={formatINR(app.incomeVerification.annualIncome)} />
                    <Detail label="ITR Years" value={String(app.incomeVerification.itrYears)} />
                    <Detail label="Status" value={app.incomeVerification.verificationStatus} />
                  </>
                ) : <p className="text-muted-foreground">Not completed</p>}
              </CardContent>
            </Card>

            {/* Underwriting */}
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">⚖️ Underwriting</CardTitle>
              </CardHeader>
              <CardContent className="text-sm space-y-1">
                {app.underwriting ? (
                  <>
                    <Detail label="Decision" value={app.underwriting.decision.toUpperCase()} />
                    <Detail label="Risk" value={`${app.underwriting.riskCategory} (${app.underwriting.riskScore}/100)`} />
                    {app.underwriting.approvedAmount && <Detail label="Approved Amount" value={formatINR(app.underwriting.approvedAmount)} />}
                    {app.underwriting.approvedRate && <Detail label="Rate" value={`${app.underwriting.approvedRate}% p.a.`} />}
                    <Detail label="Conditions" value={app.underwriting.conditions.join(', ')} />
                  </>
                ) : <p className="text-muted-foreground">Not completed</p>}
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        {/* Agent Activity Log */}
        <TabsContent value="agents">
          <Card>
            <CardContent className="pt-6">
              <ScrollArea className="h-[400px]">
                {app.agentActivities.length === 0 ? (
                  <p className="text-sm text-muted-foreground text-center py-4">No agent activities recorded</p>
                ) : (
                  <div className="space-y-2">
                    {app.agentActivities.map(act => (
                      <div key={act.id} className={`flex items-start gap-2 p-3 rounded-lg text-sm
                        ${act.status === 'completed' ? 'bg-green-50' : ''}
                        ${act.status === 'running' ? 'bg-blue-50' : ''}
                        ${act.status === 'failed' ? 'bg-red-50' : ''}
                      `}>
                        <AgentIcon agentType={act.agentType} />
                        <div className="flex-1">
                          <div className="font-medium">{act.agentName}: {act.action}</div>
                          <div className="text-xs text-muted-foreground">{act.detail}</div>
                          <div className="text-[10px] text-muted-foreground mt-1">
                            {new Date(act.timestamp).toLocaleString('en-IN')}
                            {act.durationMs && ` · ${act.durationMs}ms`}
                          </div>
                        </div>
                        <span className={`text-xs font-medium px-1.5 py-0.5 rounded
                          ${act.status === 'completed' ? 'text-green-700 bg-green-100' : ''}
                          ${act.status === 'running' ? 'text-blue-700 bg-blue-100' : ''}
                          ${act.status === 'failed' ? 'text-red-700 bg-red-100' : ''}
                        `}>{act.status}</span>
                      </div>
                    ))}
                  </div>
                )}
              </ScrollArea>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Agent Communication */}
        <TabsContent value="communication">
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">Agent Communication</CardTitle>
              <CardDescription>Messages sent to the applicant by AI agents during processing</CardDescription>
            </CardHeader>
            <CardContent>
              <ScrollArea className="h-[400px]">
                {app.chatHistory.length === 0 ? (
                  <p className="text-sm text-muted-foreground text-center py-4">No agent messages for this application</p>
                ) : (
                  <div className="space-y-3">
                    {app.chatHistory.map(msg => (
                      <div key={msg.id} className={`flex gap-2 ${msg.role === 'system' ? 'justify-center' : ''}`}>
                        {msg.agentType && <AgentIcon agentType={msg.agentType} />}
                        <div className={`rounded-lg p-3 text-sm max-w-[90%] ${msg.role === 'agent' ? 'bg-muted' : 'bg-primary/10'}`}>
                          <p className="whitespace-pre-wrap">{msg.content}</p>
                          <span className="text-[10px] text-muted-foreground mt-1 block">
                            {new Date(msg.timestamp).toLocaleTimeString('en-IN')}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </ScrollArea>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Officer Actions — hidden for terminal states */}
        {!['approved', 'sanctioned', 'rejected', 'disbursed'].includes(app.status) && (
        <TabsContent value="actions">
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">Officer Decision</CardTitle>
              <CardDescription>
                {app.status === 'pending_approval'
                  ? 'This application requires your approval before sanction'
                  : 'Override the AI agent\'s decision if needed'}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {/* Pending Approval Banner */}
              {app.status === 'pending_approval' && (
                <div className="bg-amber-50 border border-amber-200 rounded-lg p-4 space-y-3">
                  <div className="flex items-center gap-2 text-amber-800 font-medium">
                    <span>Requires Officer Approval</span>
                  </div>

                  {/* Amount comparison */}
                  <div className="grid grid-cols-2 gap-4 text-sm">
                    <div>
                      <p className="text-muted-foreground">Requested Amount</p>
                      <p className="font-semibold text-lg">{formatINR(app.requestedAmount)}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Eligible / Approved Amount</p>
                      <p className="font-semibold text-lg">
                        {app.underwriting?.approvedAmount
                          ? formatINR(app.underwriting.approvedAmount)
                          : app.eligibility?.recommendedAmount
                            ? formatINR(app.eligibility.recommendedAmount)
                            : 'N/A'}
                      </p>
                    </div>
                  </div>

                  {/* Risk info */}
                  {app.underwriting && (
                    <div className="flex gap-4 text-sm">
                      <div>
                        <span className="text-muted-foreground">Risk: </span>
                        <span className={`font-medium ${
                          app.underwriting.riskCategory === 'high' || app.underwriting.riskCategory === 'very_high'
                            ? 'text-red-600' : 'text-green-600'
                        }`}>
                          {app.underwriting.riskCategory.toUpperCase()}
                        </span>
                        <span className="text-muted-foreground ml-1">({app.underwriting.riskScore}/100)</span>
                      </div>
                      {app.underwriting.approvedRate && (
                        <div>
                          <span className="text-muted-foreground">Rate: </span>
                          <span className="font-medium">{app.underwriting.approvedRate}% p.a.</span>
                        </div>
                      )}
                    </div>
                  )}

                  {app.underwriting?.approvedAmount && app.underwriting.approvedAmount < app.requestedAmount && (
                    <p className="text-xs text-amber-700">
                      Note: Approved amount is lower than requested. Sanction will proceed at the approved amount.
                    </p>
                  )}
                </div>
              )}

              <div className="space-y-2">
                <label className="text-sm font-medium">Remarks</label>
                <Textarea
                  value={officerRemarks}
                  onChange={e => onRemarksChange(e.target.value)}
                  placeholder="Enter remarks for your decision..."
                  rows={3}
                />
              </div>
              <div className="flex gap-3">
                {app.status === 'pending_approval' ? (
                  <>
                    <Button
                      variant="default"
                      className="bg-green-600 hover:bg-green-700"
                      onClick={() => onOverride(app.id, 'approved')}
                      disabled={isResuming}
                    >
                      {isResuming ? 'Resuming Pipeline...' : 'Approve & Proceed to Sanction'}
                    </Button>
                    <Button
                      variant="destructive"
                      onClick={() => onOverride(app.id, 'rejected')}
                      disabled={isResuming}
                    >
                      Reject
                    </Button>
                  </>
                ) : (
                  <>
                    <Button
                      variant="default"
                      className="bg-green-600 hover:bg-green-700"
                      onClick={() => onOverride(app.id, 'approved')}
                    >
                      Approve
                    </Button>
                    <Button
                      variant="destructive"
                      onClick={() => onOverride(app.id, 'rejected')}
                    >
                      Reject
                    </Button>
                  </>
                )}
              </div>
              <p className="text-xs text-muted-foreground">
                Note: Manual overrides are logged and auditable per RBI Digital Lending Guidelines 2022.
              </p>
            </CardContent>
          </Card>
        </TabsContent>
        )}
      </Tabs>
    </div>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-2">
      <span className="text-muted-foreground">{label}:</span>
      <span className="font-medium text-right">{value}</span>
    </div>
  );
}
