import React, { useState, useRef, useEffect } from 'react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Progress } from '@/components/ui/progress';
import { StatusBadge, StageBadge, StageProgressBar, AgentIcon, formatINR } from '@/components/shared/LoanComponents';
import { submitApplication, streamPipeline, mapApplication, extractDocuments } from '@/services/api';
import { toast } from 'sonner';
import type {
  LoanApplication,
  LoanType,
  EmploymentType,
  ChatMessage,
  AgentActivity,
  LoanStage,
  ApplicationStatus,
  ExtractedDocumentData,
} from '@/types/loan';
import { LOAN_TYPE_LABELS } from '@/types/loan';
import { ExtractedDataReview } from './ExtractedDataReview';

interface CustomerPortalProps {
  applications: LoanApplication[];
  onApplicationsChange: (apps: LoanApplication[]) => void;
  onRefresh: () => Promise<void>;
}

export function CustomerPortal({ applications, onApplicationsChange, onRefresh }: CustomerPortalProps) {
  const [activeTab, setActiveTab] = useState<string>('apply');
  const [selectedApp, setSelectedApp] = useState<LoanApplication | null>(null);
  const [isProcessing, setIsProcessing] = useState(false);

  // form
  const [loanType, setLoanType] = useState<LoanType>('home');
  const [amount, setAmount] = useState('2500000');
  const [tenure, setTenure] = useState('240');
  const [purpose, setPurpose] = useState('Purchase of residential property');
  const [fullName, setFullName] = useState('Aarav Kumar');
  const [email, setEmail] = useState('aarav.kumar@example.com');
  const [phone, setPhone] = useState('9876543210');
  const [dob, setDob] = useState('1990-05-15');
  const [address, setAddress] = useState('123, MG Road');
  const [city, setCity] = useState('Pune');
  const [state, setState] = useState('Maharashtra');
  const [pincode, setPincode] = useState('411001');
  const [employmentType, setEmploymentType] = useState<EmploymentType>('salaried');
  const [annualIncome, setAnnualIncome] = useState('720000');

  // live chat
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [activities, setActivities] = useState<AgentActivity[]>([]);
  const chatEndRef = useRef<HTMLDivElement>(null);
  const closeStreamRef = useRef<(() => void) | null>(null);

  // document upload
  const [aadhaarFile, setAadhaarFile] = useState<File | null>(null);
  const [form16File, setForm16File] = useState<File | null>(null);
  const [isExtracting, setIsExtracting] = useState(false);
  const [extractedData, setExtractedData] = useState<ExtractedDocumentData | null>(null);
  const aadhaarInputRef = useRef<HTMLInputElement>(null);
  const form16InputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [chatMessages]);

  // Keep selectedApp in sync when applications prop updates (e.g. after officer approval)
  useEffect(() => {
    if (selectedApp && !isProcessing) {
      const updated = applications.find(a => a.id === selectedApp.id);
      if (updated && (updated.status !== selectedApp.status || updated.currentStage !== selectedApp.currentStage)) {
        setSelectedApp(updated);
      }
    }
  }, [applications]);

  // cleanup SSE on unmount
  useEffect(() => {
    return () => { closeStreamRef.current?.(); };
  }, []);

  const handleExtractDocuments = async () => {
    if (!aadhaarFile || !form16File) {
      toast.error('Please upload both Aadhaar and Form 16 PDFs');
      return;
    }

    setIsExtracting(true);
    try {
      const extracted = await extractDocuments(aadhaarFile, form16File);
      setExtractedData(extracted);
      toast.success('Documents extracted successfully! Review the data below.');
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to extract documents';
      toast.error(message);
    } finally {
      setIsExtracting(false);
    }
  };

  const handleFillForm = () => {
    if (!extractedData) return;

    if (extractedData.fullName) setFullName(extractedData.fullName);
    if (extractedData.dateOfBirth) setDob(extractedData.dateOfBirth);
    if (extractedData.address) setAddress(extractedData.address);
    if (extractedData.city) setCity(extractedData.city);
    if (extractedData.state) setState(extractedData.state);
    if (extractedData.pincode) setPincode(extractedData.pincode);
    if (extractedData.annualIncome) setAnnualIncome(String(extractedData.annualIncome));
    if (extractedData.employmentType) {
      setEmploymentType(extractedData.employmentType as EmploymentType);
    }

    toast.success('Form filled with extracted data. Review and submit.');
    setActiveTab('apply');
  };

  const handleReExtract = () => {
    setExtractedData(null);
    setAadhaarFile(null);
    setForm16File(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!fullName || !email || !phone) {
      toast.error('Please fill in all required fields');
      return;
    }

    if (!annualIncome || Number(annualIncome) <= 0) {
      toast.error('Please enter your annual income');
      return;
    }

    setChatMessages([]);
    setActivities([]);
    setIsProcessing(true);
    setActiveTab('applications');

    try {
      // 1. Submit to Python backend
      const { id, application_number } = await submitApplication({
        loan_type: loanType,
        requested_amount: Number(amount),
        requested_tenure_months: Number(tenure),
        purpose,
        applicant: {
          full_name: fullName,
          email,
          phone,
          date_of_birth: dob,
          gender: 'male',
          address,
          city,
          state,
          pincode,
          employment_type: employmentType,
          annual_income: Number(annualIncome),
        },
      });

      // Set an initial placeholder so the detail panel shows immediately
      const placeholder: LoanApplication = {
        id,
        applicationNumber: application_number,
        loanType,
        requestedAmount: Number(amount),
        requestedTenureMonths: Number(tenure),
        purpose,
        applicant: { fullName, email, phone, dateOfBirth: dob, gender: 'male', address, city, state, pincode, employmentType, annualIncome: Number(annualIncome) },
        currentStage: 'kyc_verification' as LoanStage,
        status: 'submitted' as ApplicationStatus,
        agentActivities: [],
        chatHistory: [],
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      };
      setSelectedApp(placeholder);

      toast.success(`Application ${application_number} submitted! AI agents are now processing.`);

      // 2. Stream pipeline via SSE
      closeStreamRef.current = streamPipeline(id, {
        onActivity: (act) => {
          setActivities(prev => {
            const idx = prev.findIndex(a => a.id === act.id);
            if (idx >= 0) {
              const updated = [...prev];
              updated[idx] = act;
              return updated;
            }
            return [...prev, act];
          });
        },
        onChat: (msg) => {
          setChatMessages(prev => [...prev, msg]);
        },
        onStageChange: (stage, status) => {
          setSelectedApp(prev => prev ? {
            ...prev,
            currentStage: stage as LoanStage,
            status: status as ApplicationStatus,
          } : prev);
        },
        onComplete: (finalApp) => {
          const mapped = mapApplication(finalApp);
          mapped.agentActivities = activities;
          mapped.chatHistory = chatMessages;
          setSelectedApp(mapped);
          onRefresh();
          setIsProcessing(false);

          if (mapped.status === 'rejected') {
            toast.error('Your application was not approved. Please review the details.');
          } else if (mapped.status === 'pending_approval') {
            toast.info('Your application is awaiting officer approval. You will be notified once reviewed.');
          } else {
            toast.success('Your loan has been processed successfully!');
          }
        },
        onError: (err) => {
          console.error('Pipeline SSE error:', err);
          toast.error('Connection to agent pipeline lost.');
          setIsProcessing(false);
        },
      });
    } catch (err) {
      console.error('Submit error:', err);
      toast.error('Failed to submit application. Is the Python backend running?');
      setIsProcessing(false);
    }
  };

  const viewExistingApp = (app: LoanApplication) => {
    setSelectedApp(app);
    setChatMessages(app.chatHistory ?? []);
    setActivities(app.agentActivities ?? []);
  };

  return (
    <div className="space-y-6">
      <Tabs value={activeTab} onValueChange={setActiveTab}>
        <TabsList className="grid w-full grid-cols-3">
          <TabsTrigger value="apply">Apply for Loan</TabsTrigger>
          <TabsTrigger value="upload">📄 Upload Documents</TabsTrigger>
          <TabsTrigger value="applications">My Applications</TabsTrigger>
        </TabsList>

        {/* -------- APPLY TAB -------- */}
        <TabsContent value="apply">
          <form onSubmit={handleSubmit}>
            <div className="grid md:grid-cols-2 gap-6">
              {/* Loan Details */}
              <Card>
                <CardHeader>
                  <CardTitle>Loan Details</CardTitle>
                  <CardDescription>Tell us about the loan you need</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="space-y-2">
                    <Label>Loan Type *</Label>
                    <Select value={loanType} onValueChange={(v) => setLoanType(v as LoanType)}>
                      <SelectTrigger><SelectValue /></SelectTrigger>
                      <SelectContent>
                        {(Object.entries(LOAN_TYPE_LABELS) as [LoanType, string][]).map(([k, v]) => (
                          <SelectItem key={k} value={k}>{v}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-2">
                    <Label>Loan Amount (₹) *</Label>
                    <Input type="number" value={amount} onChange={e => setAmount(e.target.value)} min={10000} />
                    <p className="text-xs text-muted-foreground">{formatINR(Number(amount))}</p>
                  </div>
                  <div className="space-y-2">
                    <Label>Tenure (months) *</Label>
                    <Input type="number" value={tenure} onChange={e => setTenure(e.target.value)} min={6} max={360} />
                  </div>
                  <div className="space-y-2">
                    <Label>Purpose</Label>
                    <Textarea value={purpose} onChange={e => setPurpose(e.target.value)} rows={2} />
                  </div>
                </CardContent>
              </Card>

              {/* Applicant Info */}
              <Card>
                <CardHeader>
                  <CardTitle>Personal Information</CardTitle>
                  <CardDescription>Your details for KYC verification</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="space-y-2">
                    <Label>Full Name *</Label>
                    <Input value={fullName} onChange={e => setFullName(e.target.value)} />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div className="space-y-2">
                      <Label>Email *</Label>
                      <Input type="email" value={email} onChange={e => setEmail(e.target.value)} />
                    </div>
                    <div className="space-y-2">
                      <Label>Phone *</Label>
                      <Input value={phone} onChange={e => setPhone(e.target.value)} />
                    </div>
                  </div>
                  <div className="space-y-2">
                    <Label>Date of Birth</Label>
                    <Input type="date" value={dob} onChange={e => setDob(e.target.value)} />
                  </div>
                  <div className="space-y-2">
                    <Label>Address</Label>
                    <Input value={address} onChange={e => setAddress(e.target.value)} />
                  </div>
                  <div className="grid grid-cols-3 gap-3">
                    <div className="space-y-2">
                      <Label>City</Label>
                      <Input value={city} onChange={e => setCity(e.target.value)} />
                    </div>
                    <div className="space-y-2">
                      <Label>State</Label>
                      <Input value={state} onChange={e => setState(e.target.value)} />
                    </div>
                    <div className="space-y-2">
                      <Label>Pincode</Label>
                      <Input value={pincode} onChange={e => setPincode(e.target.value)} />
                    </div>
                  </div>
                </CardContent>
              </Card>

              {/* Income Details */}
              <Card className="md:col-span-2">
                <CardHeader>
                  <CardTitle>Income Details</CardTitle>
                  <CardDescription>Your employment and income information for eligibility assessment</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="grid sm:grid-cols-2 gap-4">
                    <div className="space-y-2">
                      <Label>Employment Type *</Label>
                      <Select value={employmentType} onValueChange={(v) => setEmploymentType(v as EmploymentType)}>
                        <SelectTrigger><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="salaried">Salaried</SelectItem>
                          <SelectItem value="business">Business / Self-Employed</SelectItem>
                        </SelectContent>
                      </Select>
                      <p className="text-xs text-muted-foreground">
                        {employmentType === 'salaried'
                          ? 'Standard FOIR limit of 55% applies'
                          : 'Business profile: FOIR capped at 50%, +0.50% rate premium'}
                      </p>
                    </div>
                    <div className="space-y-2">
                      <Label>Annual Income (₹) *</Label>
                      <Input
                        type="number"
                        value={annualIncome}
                        onChange={e => setAnnualIncome(e.target.value)}
                        min={0}
                      />
                      <p className="text-xs text-muted-foreground">
                        {formatINR(Number(annualIncome))} per year · {formatINR(Math.round(Number(annualIncome) / 12))} per month
                      </p>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </div>

            <div className="mt-6">
              <Button type="submit" size="lg" className="w-full h-12 text-lg" disabled={isProcessing}>
                {isProcessing ? '🤖 AI Agents Processing...' : '🚀 Submit Application — AI Agents Will Process'}
              </Button>
            </div>
          </form>
        </TabsContent>

        {/* -------- UPLOAD DOCUMENTS TAB -------- */}
        <TabsContent value="upload">
          <div className="max-w-2xl mx-auto space-y-6">
            {extractedData ? (
              <ExtractedDataReview
                data={extractedData}
                onFillForm={handleFillForm}
                onReExtract={handleReExtract}
              />
            ) : (
              <>
                <Card>
                  <CardHeader>
                    <CardTitle>Upload Identity & Income Documents</CardTitle>
                    <CardDescription>
                      Upload your Aadhaar card and Form 16 PDFs. Our AI agent will extract your details for review.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-6">
                    {/* Aadhaar Upload */}
                    <div className="space-y-2">
                      <Label className="text-base font-medium">Aadhaar Card (PDF) *</Label>
                      <p className="text-xs text-muted-foreground">
                        Provides: Name, Date of Birth, Gender, Address, Aadhaar Number
                      </p>
                      <div
                        onClick={() => aadhaarInputRef.current?.click()}
                        className={`border-2 border-dashed rounded-lg p-6 text-center cursor-pointer transition-colors
                          ${aadhaarFile ? 'border-green-400 bg-green-50' : 'border-muted-foreground/25 hover:border-primary/50 hover:bg-muted/30'}
                        `}
                      >
                        <input
                          ref={aadhaarInputRef}
                          type="file"
                          accept="application/pdf"
                          className="hidden"
                          onChange={(e) => setAadhaarFile(e.target.files?.[0] ?? null)}
                        />
                        {aadhaarFile ? (
                          <div className="space-y-1">
                            <p className="text-sm font-medium text-green-700">✅ {aadhaarFile.name}</p>
                            <p className="text-xs text-muted-foreground">
                              {(aadhaarFile.size / 1024).toFixed(1)} KB — Click to change
                            </p>
                          </div>
                        ) : (
                          <div className="space-y-1">
                            <p className="text-2xl">🪪</p>
                            <p className="text-sm text-muted-foreground">Click to upload Aadhaar PDF</p>
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Form 16 Upload */}
                    <div className="space-y-2">
                      <Label className="text-base font-medium">Form 16 — Salary Certificate (PDF) *</Label>
                      <p className="text-xs text-muted-foreground">
                        Provides: PAN Number, Employer Name, Annual Income, Employment Type
                      </p>
                      <div
                        onClick={() => form16InputRef.current?.click()}
                        className={`border-2 border-dashed rounded-lg p-6 text-center cursor-pointer transition-colors
                          ${form16File ? 'border-green-400 bg-green-50' : 'border-muted-foreground/25 hover:border-primary/50 hover:bg-muted/30'}
                        `}
                      >
                        <input
                          ref={form16InputRef}
                          type="file"
                          accept="application/pdf"
                          className="hidden"
                          onChange={(e) => setForm16File(e.target.files?.[0] ?? null)}
                        />
                        {form16File ? (
                          <div className="space-y-1">
                            <p className="text-sm font-medium text-green-700">✅ {form16File.name}</p>
                            <p className="text-xs text-muted-foreground">
                              {(form16File.size / 1024).toFixed(1)} KB — Click to change
                            </p>
                          </div>
                        ) : (
                          <div className="space-y-1">
                            <p className="text-2xl">📋</p>
                            <p className="text-sm text-muted-foreground">Click to upload Form 16 PDF</p>
                          </div>
                        )}
                      </div>
                    </div>

                    <Button
                      onClick={handleExtractDocuments}
                      size="lg"
                      className="w-full h-12 text-lg"
                      disabled={!aadhaarFile || !form16File || isExtracting}
                    >
                      {isExtracting
                        ? '🤖 AI Extracting Data...'
                        : '🔍 Extract Document Data'}
                    </Button>

                    {isExtracting && (
                      <div className="space-y-2">
                        <Progress value={undefined} className="h-2 animate-pulse" />
                        <p className="text-sm text-center text-muted-foreground">
                          Document Extraction Agent is reading your PDFs...
                        </p>
                      </div>
                    )}
                  </CardContent>
                </Card>

                <Card className="bg-muted/30">
                  <CardContent className="pt-6">
                    <div className="flex gap-3 items-start">
                      <span className="text-xl">💡</span>
                      <div className="text-sm text-muted-foreground space-y-1">
                        <p className="font-medium text-foreground">How it works</p>
                        <ol className="list-decimal list-inside space-y-0.5">
                          <li>Upload your Aadhaar card and Form 16 as PDF files</li>
                          <li>Our AI Document Extraction Agent reads and extracts key information</li>
                          <li>Review the extracted data and verify accuracy</li>
                          <li>Click "Fill Application Form" to populate the loan application</li>
                          <li>Add loan details (type, amount, tenure) and submit</li>
                        </ol>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </>
            )}
          </div>
        </TabsContent>

        {/* -------- MY APPLICATIONS TAB -------- */}
        <TabsContent value="applications">
          <div className="grid lg:grid-cols-3 gap-6">
            {/* Application List */}
            <div className="lg:col-span-1">
              <Card className="h-full">
                <CardHeader>
                  <CardTitle className="text-base">My Applications</CardTitle>
                  <CardDescription>{applications.length} total</CardDescription>
                </CardHeader>
                <CardContent className="p-0">
                  <ScrollArea className="h-[600px]">
                    <div className="space-y-1 px-4 pb-4">
                      {applications.length === 0 && !selectedApp ? (
                        <p className="text-sm text-muted-foreground py-4 text-center">No applications yet</p>
                      ) : (
                        <>
                          {/* Show processing placeholder at top if it's not yet in the list */}
                          {isProcessing && selectedApp && !applications.find(a => a.id === selectedApp.id) && (
                            <div
                              className="p-3 rounded-lg bg-primary/10 border border-primary/20"
                            >
                              <div className="flex items-center justify-between mb-1">
                                <span className="font-medium text-sm">{selectedApp.applicationNumber}</span>
                                <StatusBadge status={selectedApp.status} />
                              </div>
                              <p className="text-xs text-muted-foreground">
                                {selectedApp.applicant.fullName} — {LOAN_TYPE_LABELS[selectedApp.loanType]}
                              </p>
                              <p className="text-xs text-blue-600 mt-1 animate-pulse">Processing...</p>
                            </div>
                          )}
                          {applications.map(app => (
                            <div
                              key={app.id}
                              onClick={() => viewExistingApp(app)}
                              className={`p-3 rounded-lg cursor-pointer transition-colors
                                ${selectedApp?.id === app.id ? 'bg-primary/10 border border-primary/20' : 'hover:bg-muted/50'}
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
                          ))}
                        </>
                      )}
                    </div>
                  </ScrollArea>
                </CardContent>
              </Card>
            </div>

            {/* Application Detail */}
            <div className="lg:col-span-2">
              {selectedApp ? (
                <div className="space-y-6">
                  {/* Application Header */}
                  <Card>
                    <CardContent className="pt-6">
                      <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
                        <div>
                          <h3 className="text-lg font-semibold">{selectedApp.applicationNumber}</h3>
                          <p className="text-sm text-muted-foreground">{LOAN_TYPE_LABELS[selectedApp.loanType]} — {formatINR(selectedApp.requestedAmount)}</p>
                        </div>
                        <div className="flex gap-2">
                          <StatusBadge status={selectedApp.status} />
                          <StageBadge stage={selectedApp.currentStage} />
                        </div>
                      </div>
                      <StageProgressBar currentStage={selectedApp.currentStage} status={selectedApp.status} />
                      {selectedApp.status === 'pending_approval' && (
                        <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 mt-2 text-sm text-amber-800">
                          Your application is awaiting officer approval. You will be notified once a decision is made.
                        </div>
                      )}
                    </CardContent>
                  </Card>

                  <div className="grid xl:grid-cols-2 gap-6">
                    {/* Agent Chat */}
                    <Card className="flex flex-col">
                      <CardHeader>
                        <CardTitle className="text-base">🤖 Agent Communication</CardTitle>
                        <CardDescription>Live updates from AI agents</CardDescription>
                      </CardHeader>
                      <CardContent className="flex-1 p-0">
                        <ScrollArea className="h-[350px] px-4 pb-4">
                          <div className="space-y-3">
                            {chatMessages.map(msg => (
                              <div key={msg.id} className={`flex gap-2 ${msg.role === 'system' ? 'justify-center' : ''}`}>
                                {msg.agentType && <AgentIcon agentType={msg.agentType} />}
                                <div className={`rounded-lg p-3 text-sm max-w-[90%]
                                  ${msg.role === 'agent' ? 'bg-muted' : 'bg-primary/10'}
                                `}>
                                  <p className="whitespace-pre-wrap">{msg.content}</p>
                                  <span className="text-[10px] text-muted-foreground mt-1 block">
                                    {new Date(msg.timestamp).toLocaleTimeString()}
                                  </span>
                                </div>
                              </div>
                            ))}
                            {isProcessing && (
                              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                                <div className="animate-pulse">⏳</div>
                                Agents are working...
                              </div>
                            )}
                            <div ref={chatEndRef} />
                          </div>
                        </ScrollArea>
                      </CardContent>
                    </Card>

                    {/* Activity Log */}
                    <Card className="flex flex-col">
                      <CardHeader>
                        <CardTitle className="text-base">📋 Agent Activity Log</CardTitle>
                        <CardDescription>Detailed processing steps</CardDescription>
                      </CardHeader>
                      <CardContent className="flex-1 p-0">
                        <ScrollArea className="h-[350px] px-4 pb-4">
                          <div className="space-y-2">
                            {activities.map(act => (
                              <div key={act.id} className={`flex items-start gap-2 p-2 rounded-md text-sm
                                ${act.status === 'completed' ? 'bg-green-50' : ''}
                                ${act.status === 'running' ? 'bg-blue-50' : ''}
                                ${act.status === 'failed' ? 'bg-red-50' : ''}
                              `}>
                                <AgentIcon agentType={act.agentType} />
                                <div className="flex-1 min-w-0">
                                  <div className="font-medium">{act.action}</div>
                                  <div className="text-xs text-muted-foreground truncate">{act.detail}</div>
                                </div>
                                <span className={`text-xs font-medium px-1.5 py-0.5 rounded
                                  ${act.status === 'completed' ? 'text-green-700 bg-green-100' : ''}
                                  ${act.status === 'running' ? 'text-blue-700 bg-blue-100' : ''}
                                  ${act.status === 'failed' ? 'text-red-700 bg-red-100' : ''}
                                  ${act.status === 'waiting' ? 'text-gray-700 bg-gray-100' : ''}
                                `}>
                                  {act.status}
                                </span>
                              </div>
                            ))}
                          </div>
                        </ScrollArea>
                      </CardContent>
                    </Card>
                  </div>

                  {/* Eligibility Summary (if available) */}
                  {selectedApp.eligibility && (
                    <Card>
                      <CardHeader>
                        <CardTitle>💰 Eligibility Summary</CardTitle>
                      </CardHeader>
                      <CardContent>
                        <div className="grid sm:grid-cols-2 md:grid-cols-4 gap-4">
                          <SummaryItem label="Max Eligible" value={formatINR(selectedApp.eligibility.maxLoanAmount)} />
                          <SummaryItem label="Interest Rate" value={`${selectedApp.eligibility.interestRate}% p.a.`} />
                          <SummaryItem label="EMI" value={formatINR(selectedApp.eligibility.emi)} />
                          <SummaryItem label="FOIR" value={`${(selectedApp.eligibility.foir * 100).toFixed(1)}%`} />
                        </div>
                        {selectedApp.eligibility.foir > 0 && (
                          <div className="mt-4 space-y-1">
                            <div className="flex justify-between text-sm">
                              <span>FOIR (Fixed Obligation to Income Ratio)</span>
                              <span>{(selectedApp.eligibility.foir * 100).toFixed(1)}%</span>
                            </div>
                            <Progress value={Math.min(selectedApp.eligibility.foir * 100, 100)} className="h-2" />
                            <p className="text-xs text-muted-foreground">RBI guideline: Max 55% FOIR</p>
                          </div>
                        )}
                      </CardContent>
                    </Card>
                  )}
                </div>
              ) : (
                <Card className="h-full flex items-center justify-center">
                  <CardContent className="py-12 text-center text-muted-foreground">
                    <p className="text-lg">Select an application to view details</p>
                    <p className="text-sm mt-1">Click on an application from the list, or submit a new one</p>
                  </CardContent>
                </Card>
              )}
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}

function SummaryItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-muted/50 rounded-lg p-3 text-center">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="text-lg font-semibold mt-1">{value}</p>
    </div>
  );
}
