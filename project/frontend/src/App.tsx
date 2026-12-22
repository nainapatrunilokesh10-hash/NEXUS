import { useEffect, useState } from 'react';
import { api, getStoredToken, setStoredToken } from './api';
import { AuthScreen } from './components/AuthScreen';
import { ComparisonView } from './components/ComparisonView';
import { DashboardView } from './components/DashboardView';
import { DnaView } from './components/DnaView';
import { EvidenceView } from './components/EvidenceView';
import { GraphView } from './components/GraphView';
import { OpportunitiesView } from './components/OpportunitiesView';
import { PapersView } from './components/PapersView';
import type { PaperSummary, UserResponse } from './types';

type Tab = 'dashboard' | 'papers' | 'dna' | 'comparison' | 'graph' | 'evidence' | 'opportunities';

const NAV_ITEMS: Array<{ id: Tab; label: string }> = [
  { id: 'dashboard', label: 'Dashboard' },
  { id: 'papers', label: 'Paper Library' },
  { id: 'dna', label: 'Research DNA' },
  { id: 'comparison', label: 'Comparison Studio' },
  { id: 'graph', label: 'Knowledge Graph' },
  { id: 'evidence', label: 'Evidence & Q&A' },
  { id: 'opportunities', label: 'Opportunities' },
];

export function App() {
  const [user, setUser] = useState<UserResponse | null>(null);
  const [booting, setBooting] = useState(true);
  const [tab, setTab] = useState<Tab>('dashboard');
  const [papers, setPapers] = useState<PaperSummary[]>([]);
  const [dnaPaperId, setDnaPaperId] = useState<number | null>(null);

  async function refreshPapers() {
    const res = await api.listPapers();
    setPapers(res.items);
  }

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setBooting(false);
      return;
    }
    api
      .me()
      .then(async (u) => {
        setUser(u);
        await refreshPapers();
      })
      .catch(() => {
        setStoredToken(null);
        setUser(null);
      })
      .finally(() => setBooting(false));
  }, []);

  async function handleAuthenticated(u: UserResponse) {
    setUser(u);
    setTab('dashboard');
    await refreshPapers();
  }

  function handleLogout() {
    setStoredToken(null);
    setUser(null);
    setPapers([]);
  }

  if (booting) {
    return (
      <div className="auth-wrapper">
        <div className="muted">Loading NEXUS...</div>
      </div>
    );
  }

  if (!user) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">N</div>
          <div className="brand-text">
            <h1>NEXUS</h1>
            <span>Research Intelligence</span>
          </div>
        </div>

        <nav className="nav-list">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              className={`nav-btn ${tab === item.id ? 'active' : ''}`}
              onClick={() => setTab(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="user-pill">
            <strong>{user.full_name}</strong>
            {user.email}
          </div>
          <button className="btn btn-sm" onClick={handleLogout}>
            Sign Out
          </button>
        </div>
      </aside>

      <main className="main-content">
        {tab === 'dashboard' && (
          <DashboardView
            papers={papers}
            onRefreshPapers={refreshPapers}
            onNavigate={(next) => setTab(next as Tab)}
          />
        )}
        {tab === 'papers' && (
          <PapersView
            papers={papers}
            onRefresh={refreshPapers}
            onOpenDna={(id) => {
              setDnaPaperId(id);
              setTab('dna');
            }}
          />
        )}
        {tab === 'dna' && <DnaView papers={papers} initialPaperId={dnaPaperId} />}
        {tab === 'comparison' && <ComparisonView papers={papers} />}
        {tab === 'graph' && <GraphView />}
        {tab === 'evidence' && <EvidenceView papers={papers} />}
        {tab === 'opportunities' && <OpportunitiesView />}
      </main>
    </div>
  );
}
