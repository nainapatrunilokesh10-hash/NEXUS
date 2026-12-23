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
import { PdfGeneratorView } from './components/PdfGeneratorView';
import type { PaperSummary, UserResponse } from './types';

type Tab = 'dashboard' | 'papers' | 'pdf-generator' | 'dna' | 'comparison' | 'graph' | 'evidence' | 'opportunities';

const NAV_ITEMS: Array<{ id: Tab; label: string }> = [
  { id: 'dashboard', label: 'Overview' },
  { id: 'papers', label: 'Paper Library' },
  { id: 'pdf-generator', label: 'PDF Generator' },
  { id: 'dna', label: 'Research DNA' },
  { id: 'comparison', label: 'Comparison Studio' },
  { id: 'graph', label: 'Knowledge Graph' },
  { id: 'evidence', label: 'Evidence & Q&A' },
  { id: 'opportunities', label: 'Opportunities' },
];

const NAV_ICONS: Record<Tab, string> = {
  dashboard: '⌂',
  papers: '▣',
  'pdf-generator': '▤',
  dna: '✧',
  comparison: '▦',
  graph: '◎',
  evidence: '❝',
  opportunities: '◇',
};

const TAB_LABELS: Record<Tab, string> = {
  dashboard: 'Overview',
  papers: 'Paper Library',
  'pdf-generator': 'PDF Generator',
  dna: 'Research DNA',
  comparison: 'Comparison Studio',
  graph: 'Knowledge Graph',
  evidence: 'Evidence & Q&A',
  opportunities: 'Opportunities',
};

export function App() {
  const [user, setUser] = useState<UserResponse | null>(null);
  const [booting, setBooting] = useState(true);
  const [tab, setTab] = useState<Tab>('dashboard');
  const [papers, setPapers] = useState<PaperSummary[]>([]);
  const [dnaPaperId, setDnaPaperId] = useState<number | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);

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
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <button className="brand" type="button" onClick={() => setTab('dashboard')}>
          <div className="brand-mark">N</div>
          <div className="brand-text">
            <span>NEXUS</span>
            <small>Research Intelligence</small>
          </div>
        </button>

        <div className="workspace-switch">
          <span className="workspace-avatar">NX</span>
          <span className="workspace-copy">
            <strong>My Workspace</strong>
            <small>Research intelligence</small>
          </span>
          <span className="chevron">⌄</span>
        </div>

        <div className="nav-label">WORKSPACE</div>
        <nav className="nav-list">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              className={`nav-btn ${tab === item.id ? 'active' : ''}`}
              onClick={() => {
                setTab(item.id);
                setSidebarOpen(false);
              }}
            >
              <span className="nav-icon">{NAV_ICONS[item.id]}</span>
              <span>{item.label}</span>
              {item.id === 'evidence' && <span className="nav-tag">AI</span>}
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="workspace-note">
            <strong>Research without limits</strong>
            <p>Keep papers, evidence and findings in one workspace.</p>
          </div>
          <div className="profile-row">
            <div className="profile-avatar">{user.full_name.charAt(0).toUpperCase() || 'U'}</div>
            <div className="user-pill">
              <strong>{user.full_name}</strong>
              <small>{user.email}</small>
            </div>
            <button className="more" onClick={handleLogout} title="Sign out">Sign out</button>
          </div>
        </div>
      </aside>

      {sidebarOpen && <button className="sidebar-backdrop" aria-label="Close menu" onClick={() => setSidebarOpen(false)} />}

      <main className="main-area">
        <header className="topbar">
          <button className="mobile-menu" aria-label="Toggle menu" onClick={() => setSidebarOpen((open) => !open)}>☰</button>
          <div className="breadcrumbs">
            <span>NEXUS</span>
            <span>/</span>
            <strong>{TAB_LABELS[tab]}</strong>
          </div>
          <div className="top-actions">
            <button className="help-button" type="button" onClick={() => setTab('evidence')}>Help & research</button>
            <div className="top-avatar">{user.full_name.charAt(0).toUpperCase() || 'U'}</div>
          </div>
        </header>

        <div className="page-content">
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
          {tab === 'pdf-generator' && (
            <PdfGeneratorView
              onPaperAdded={refreshPapers}
              onNavigatePapers={() => setTab('papers')}
            />
          )}
          {tab === 'dna' && <DnaView papers={papers} initialPaperId={dnaPaperId} />}
          {tab === 'comparison' && <ComparisonView papers={papers} />}
          {tab === 'graph' && <GraphView />}
          {tab === 'evidence' && <EvidenceView papers={papers} />}
          {tab === 'opportunities' && <OpportunitiesView />}
        </div>
        <footer className="footer">NEXUS <span>•</span> Research intelligence, organized.</footer>
      </main>
    </div>
  );
}
