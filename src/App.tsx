import { useState, useEffect, useCallback } from 'react';
import { Button } from '@/components/ui/button';
import { CustomerPortal } from '@/components/customer/CustomerPortal';
import { OfficerPortal } from '@/components/officer/OfficerPortal';
import { Toaster } from '@/components/ui/sonner';
import { listApplications, resetDatabase } from '@/services/api';
import { toast } from 'sonner';
import type { LoanApplication, PortalMode } from '@/types/loan';

function App() {
  const [portalMode, setPortalMode] = useState<PortalMode>('customer');
  const [applications, setApplications] = useState<LoanApplication[]>([]);

  const refreshApplications = useCallback(async () => {
    try {
      const apps = await listApplications();
      setApplications(apps);
    } catch {
      // Backend may not be running yet; keep whatever we have
    }
  }, []);

  const handleResetDatabase = useCallback(async () => {
    if (!window.confirm('Are you sure you want to reset the database? All applications will be deleted.')) {
      return;
    }
    try {
      await resetDatabase();
      setApplications([]);
      toast.success('Database reset successfully. All applications deleted.');
    } catch {
      toast.error('Failed to reset database. Is the backend running?');
    }
  }, []);

  // Load persisted applications from SQLite on mount
  useEffect(() => {
    refreshApplications();
  }, [refreshApplications]);

  return (
    <div className="min-h-screen bg-background font-sans">
      {/* Header */}
      <header className="border-b border-border bg-card/50 backdrop-blur-sm sticky top-0 z-50">
        <div className="container mx-auto px-4 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-primary/10 text-xl">🏦</div>
              <div>
                <h1 className="text-xl font-semibold text-foreground">LoanFlow AI</h1>
                <p className="text-xs text-muted-foreground">
                  Agentic Loan Origination • Microsoft Agent Framework + GPT 5.4
                </p>
              </div>
            </div>

            {/* Portal Switcher + Reset */}
            <div className="flex items-center gap-3">
              <div className="flex items-center gap-2 bg-muted rounded-lg p-1">
                <Button
                  variant={portalMode === 'customer' ? 'default' : 'ghost'}
                  size="sm"
                  onClick={() => setPortalMode('customer')}
                >
                  👤 Customer Portal
                </Button>
                <Button
                  variant={portalMode === 'officer' ? 'default' : 'ghost'}
                  size="sm"
                  onClick={() => setPortalMode('officer')}
                >
                  🏦 Officer Portal
                </Button>
              </div>
              <Button
                variant="outline"
                size="sm"
                className="text-destructive border-destructive/30 hover:bg-destructive/10"
                onClick={handleResetDatabase}
              >
                🗑️ Reset DB
              </Button>
            </div>
          </div>
        </div>
      </header>

      <main className="container mx-auto px-4 py-6">
        <div className="max-w-7xl mx-auto">
          {portalMode === 'customer' ? (
            <CustomerPortal
              applications={applications}
              onApplicationsChange={setApplications}
              onRefresh={refreshApplications}
            />
          ) : (
            <OfficerPortal
              applications={applications}
              onApplicationsChange={setApplications}
              onRefresh={refreshApplications}
            />
          )}
        </div>
      </main>

      {/* Footer */}
      <footer className="border-t border-border mt-8 py-4">
        <div className="container mx-auto px-4 text-center text-xs text-muted-foreground">
          <p>LoanFlow AI — Powered by Microsoft Agent Framework + GPT 5.4</p>
          <p className="mt-1">Compliant with RBI Digital Lending Guidelines 2022 • For Indian Banks</p>
        </div>
      </footer>

      <Toaster />
    </div>
  );
}

export default App;