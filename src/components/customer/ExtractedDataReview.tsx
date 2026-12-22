import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Separator } from '@/components/ui/separator';
import { formatINR } from '@/components/shared/LoanComponents';
import type { ExtractedDocumentData } from '@/types/loan';

interface ExtractedDataReviewProps {
  data: ExtractedDocumentData;
  onFillForm: () => void;
  onReExtract: () => void;
}

function FieldItem({ label, value, isCurrency }: {
  label: string;
  value: string | number | undefined;
  isCurrency?: boolean;
}) {
  const hasValue = value !== undefined && value !== null && value !== '' && value !== 0;
  const displayValue = isCurrency && typeof value === 'number'
    ? formatINR(value)
    : String(value ?? '');

  return (
    <div className="space-y-1">
      <div className="flex items-center gap-2">
        <span className="text-xs text-muted-foreground">{label}</span>
        {hasValue ? (
          <span className="inline-flex items-center px-1.5 py-0.5 rounded-full text-[10px] font-medium bg-green-100 text-green-700">
            Extracted
          </span>
        ) : (
          <span className="inline-flex items-center px-1.5 py-0.5 rounded-full text-[10px] font-medium bg-amber-100 text-amber-700">
            Missing
          </span>
        )}
      </div>
      <p className={`text-sm font-medium ${hasValue ? '' : 'text-muted-foreground italic'}`}>
        {hasValue ? displayValue : 'Not found in document'}
      </p>
    </div>
  );
}

function countExtracted(data: ExtractedDocumentData): number {
  const fields: (string | number | undefined)[] = [
    data.fullName, data.dateOfBirth, data.gender, data.aadhaarNumber, data.panNumber,
    data.address, data.city, data.state, data.pincode,
    data.employer, data.annualIncome, data.employmentType,
  ];
  return fields.filter(v => v !== undefined && v !== null && v !== '' && v !== 0).length;
}

export function ExtractedDataReview({ data, onFillForm, onReExtract }: ExtractedDataReviewProps) {
  const extracted = countExtracted(data);
  const total = 12;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Extracted Document Data</CardTitle>
        <CardDescription>
          Review the information extracted from your documents before filling the application form.
        </CardDescription>
        <div className="flex items-center gap-2 pt-1">
          <div className="flex-1 h-2 rounded-full bg-muted overflow-hidden">
            <div
              className="h-full rounded-full bg-green-500 transition-all"
              style={{ width: `${(extracted / total) * 100}%` }}
            />
          </div>
          <span className="text-xs text-muted-foreground whitespace-nowrap">
            {extracted} of {total} fields extracted
          </span>
        </div>
      </CardHeader>

      <CardContent className="space-y-6">
        {/* Personal Information */}
        <div className="space-y-3">
          <h4 className="text-sm font-semibold flex items-center gap-2">
            <span>👤</span> Personal Information
          </h4>
          <div className="grid sm:grid-cols-2 gap-4">
            <FieldItem label="Full Name" value={data.fullName} />
            <FieldItem label="Date of Birth" value={data.dateOfBirth} />
            <FieldItem label="Gender" value={data.gender} />
            <FieldItem label="Aadhaar Number" value={data.aadhaarNumber} />
            <FieldItem label="PAN Number" value={data.panNumber} />
          </div>
        </div>

        <Separator />

        {/* Address */}
        <div className="space-y-3">
          <h4 className="text-sm font-semibold flex items-center gap-2">
            <span>📍</span> Address
          </h4>
          <div className="grid sm:grid-cols-2 gap-4">
            <div className="sm:col-span-2">
              <FieldItem label="Address" value={data.address} />
            </div>
            <FieldItem label="City" value={data.city} />
            <FieldItem label="State" value={data.state} />
            <FieldItem label="Pincode" value={data.pincode} />
          </div>
        </div>

        <Separator />

        {/* Financial Information */}
        <div className="space-y-3">
          <h4 className="text-sm font-semibold flex items-center gap-2">
            <span>💰</span> Financial Information
          </h4>
          <div className="grid sm:grid-cols-2 gap-4">
            <FieldItem label="Employer" value={data.employer} />
            <FieldItem label="Annual Income" value={data.annualIncome} isCurrency />
            <FieldItem label="Employment Type" value={data.employmentType} />
          </div>
        </div>

        <Separator />

        {/* Actions */}
        <div className="flex gap-3 pt-2">
          <Button variant="outline" onClick={onReExtract}>
            Re-upload Documents
          </Button>
          <Button onClick={onFillForm} className="flex-1">
            Fill Application Form →
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
