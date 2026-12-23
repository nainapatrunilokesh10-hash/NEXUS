export interface HealthResponse {
  status: string;
  app_name: string;
  version: string;
  environment: string;
  database_connected: boolean;
  database_dialect: string;
  capabilities: {
    llm_configured: boolean;
    llm_provider: string;
    ocr_enabled: boolean;
    ocr_binary_available: boolean;
    pdf_parser_installed: boolean;
    embedding_backend: string;
    graph_backend: string;
  };
}

export interface UserResponse {
  id: number;
  email: string;
  full_name: string;
  institution: string | null;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in_minutes: number;
  user: UserResponse;
}

export type EpistemicType =
  | 'extracted_fact'
  | 'cross_paper_pattern'
  | 'ai_interpretation'
  | 'future_hypothesis';

export interface PaperSummary {
  id: number;
  original_filename: string;
  file_size_bytes: number;
  page_count: number;
  is_scanned: boolean;
  ocr_applied: boolean;
  is_demo: boolean;
  title: string | null;
  authors: string[];
  publication_year: number | null;
  abstract: string | null;
  status: string;
  progress_pct: number;
  status_message: string | null;
  error_message: string | null;
  extraction_mode: string | null;
  created_at: string;
  updated_at: string;
}

export interface ExtractedSection {
  id: number;
  section_name: string;
  content: string;
  page_start: number | null;
  page_end: number | null;
  sequence_index: number;
  char_count: number;
}

export interface PaperDetail extends PaperSummary {
  sha256_hash: string;
  sections: ExtractedSection[];
}

export interface BatchUploadResponse {
  total_files: number;
  uploaded_count: number;
  duplicate_count: number;
  rejected_count: number;
  failed_count: number;
  results: Array<{
    filename: string;
    outcome: string;
    message: string;
    paper_id: number | null;
    duplicate_of_paper_id: number | null;
    status: string | null;
    page_count: number | null;
    section_count: number | null;
    auto_analysis_completed?: boolean;
    auto_compared_count?: number;
    auto_compare_summary?: string | null;
  }>;
}

export interface EntityItem {
  id: number;
  name: string;
  normalized_name: string;
}

export interface EvidenceItem {
  id: number;
  paper_id: number;
  paper_title?: string;
  section_id: number | null;
  section_name?: string | null;
  field_name: string;
  claim: string;
  passage: string;
  page_number: number | null;
  epistemic_type: EpistemicType;
  confidence: string;
  created_at?: string;
}

export interface ResearchDNA {
  id: number;
  paper_id: number;
  research_problem: string | null;
  research_objective: string | null;
  methodology: string | null;
  algorithms: string[];
  datasets: string[];
  experimental_setup: string | null;
  evaluation_metrics: string[];
  results_summary: string | null;
  key_findings: string[];
  limitations: string[];
  future_directions: string[];
  missing_fields: string[];
  extraction_mode: string;
  methodologies: EntityItem[];
  dataset_entities: EntityItem[];
  algorithm_entities: EntityItem[];
  topics: EntityItem[];
  evidence_count: number;
  updated_at: string;
}

export interface PaperAnalysisResponse {
  paper: PaperSummary;
  dna: ResearchDNA;
  evidence: EvidenceItem[];
}

export interface DNACompareResponse {
  papers: PaperSummary[];
  shared_algorithms: string[];
  shared_datasets: string[];
  shared_metrics: string[];
  shared_methodologies: string[];
  shared_topics: string[];
  field_diffs: Array<{
    field_name: string;
    field_type: string;
    meaning?: string;
    values_by_paper: Record<string, string[] | string | null>;
    common_items: string[];
    partial_overlaps?: Record<string, number[]>;
    unique_by_paper: Record<string, string[]>;
    coverage_count: number;
    missing_paper_ids: number[];
  }>;
  omitted_empty_fields?: string[];
  completeness_by_paper?: Record<string, number>;
  completeness_formula?: string;
  epistemic_type: EpistemicType;
  note: string;
}

export interface AspectCoverageItem {
  aspect: string;
  label: string;
  covered_count: number;
  total_papers: number;
  coverage_pct: number;
  meaning?: string;
  missing_paper_ids: number[];
}

export interface IntegrationStatusResponse {
  gemini_configured: boolean;
  gemini_model: string;
  scispace_configured: boolean;
  external_fallback_enabled: boolean;
  auto_compare_on_upload: boolean;
  max_recent_window_days: number;
}

export interface ExternalPaperCandidate {
  paper_id: string;
  title: string;
  authors: string[];
  published_date: string;
  days_old: number;
  source: string;
  abstract: string | null;
  url: string | null;
  venue: string | null;
  methodologies: string[];
  algorithms: string[];
  datasets: string[];
  evaluation_metrics: string[];
  key_findings: string[];
  limitations: string[];
  relevance_score: number;
}

export interface AspectComparisonRow {
  aspect: string;
  label: string;
  meaning?: string;
  target_value: string;
  compared_summary: string;
  overlap_notes: string;
  gap_or_delta: string;
  reason?: string;
  overlap_pct?: number | null;
  overlap_formula?: string;
}

export interface AutoCompareResponse {
  target_paper_id: number;
  target_paper_title: string;
  existing_papers_count: number;
  synthesis_mode: string;
  overall_summary: string;
  valid_aspects_compared?: number;
  omitted_null_aspects?: string[];
  overall_overlap_pct?: number | null;
  overall_overlap_formula?: string;
  similarity_highlights: Array<{
    source_paper_id: number;
    target_paper_id: number;
    source_title: string;
    target_title: string;
    similarity_score: number;
    shared_entities: string[];
    relationship_type: string;
  }>;
  aspect_comparisons: AspectComparisonRow[];
  shared_strengths: string[];
  key_differences: string[];
  missing_aspects_in_target: string[];
  conflict_candidates: Array<{
    shared_context: string;
    paper_a_id: number;
    paper_a_title: string;
    paper_a_claim: string;
    paper_b_id: number;
    paper_b_title: string;
    paper_b_claim: string;
    rationale: string;
    confidence: string;
    epistemic_type: EpistemicType;
  }>;
  epistemic_type: EpistemicType;
  notes: string;
}

export interface LatestPapersCompareResponse {
  target_paper_id: number;
  target_paper_title: string;
  search_query: string;
  window_start: string;
  window_end: string;
  max_days: number;
  discovery_source: string;
  synthesis_mode: string;
  latest_papers_found: number;
  valid_aspects_compared?: number;
  omitted_null_aspects?: string[];
  overall_overlap_pct?: number | null;
  overall_overlap_formula?: string;
  latest_papers: ExternalPaperCandidate[];
  overall_summary: string;
  aspect_comparisons: AspectComparisonRow[];
  novelty_assessment: string;
  advancements_in_latest: string[];
  recommended_followups: string[];
  missing_aspects_in_target: string[];
  epistemic_type: EpistemicType;
  notes: string;
}

export interface EntityFrequencyItem {
  name: string;
  count: number;
  percentage: number;
  paper_ids: number[];
}

export interface CrossPaperComparisonResponse {
  papers_analyzed: number;
  embedding_backend: string;
  matrix_rows: Array<{
    paper_id: number;
    title: string;
    publication_year: number | null;
    extraction_mode: string | null;
    methodologies: string[];
    algorithms: string[];
    datasets: string[];
    evaluation_metrics: string[];
    topics: string[];
    research_problem?: string | null;
    research_objective: string | null;
    methodology?: string | null;
    experimental_setup?: string | null;
    results_summary?: string | null;
    key_findings: string[];
    limitations: string[];
    future_directions?: string[];
    missing_fields?: string[];
    completeness_score?: number;
  }>;
  methodology_frequency: EntityFrequencyItem[];
  dataset_frequency: EntityFrequencyItem[];
  algorithm_frequency: EntityFrequencyItem[];
  metric_frequency: EntityFrequencyItem[];
  topic_frequency: EntityFrequencyItem[];
  repeated_limitations: Array<{
    theme: string;
    count: number;
    paper_ids: number[];
    sample_statements: string[];
    epistemic_type: EpistemicType;
  }>;
  conflict_candidates: Array<{
    shared_context: string;
    paper_a_id: number;
    paper_a_title: string;
    paper_a_claim: string;
    paper_b_id: number;
    paper_b_title: string;
    paper_b_claim: string;
    rationale: string;
    confidence: string;
    epistemic_type: EpistemicType;
  }>;
  aspect_coverage?: AspectCoverageItem[];
  similarity_matrix: {
    paper_ids: number[];
    paper_titles: string[];
    matrix: number[][];
    top_pairs: Array<{
      source_paper_id: number;
      target_paper_id: number;
      source_title: string;
      target_title: string;
      similarity_score: number;
      shared_entities: string[];
      relationship_type: string;
    }>;
    clusters: Array<{
      cluster_id: number;
      label: string;
      top_terms: string[];
      paper_ids: number[];
      paper_titles: string[];
    }>;
    embedding_backend: string;
  };
  epistemic_note: string;
}

export interface SemanticSearchResponse {
  query: string;
  backend: string;
  total_hits: number;
  results: Array<{
    paper_id: number;
    paper_title: string;
    section_id: number;
    section_name: string;
    page_number: number | null;
    snippet: string;
    score: number;
    epistemic_type: EpistemicType;
  }>;
}

export interface EvidenceListResponse {
  total: number;
  offset: number;
  limit: number;
  counts_by_epistemic_type: Record<string, number>;
  items: EvidenceItem[];
}

export interface EvidenceAskResponse {
  question: string;
  answer: string;
  grounded: boolean;
  mode: string;
  citations: Array<{
    paper_id: number;
    paper_title: string;
    section_id: number;
    section_name: string;
    page_number: number | null;
    snippet: string;
    score: number;
  }>;
  epistemic_type: EpistemicType;
  limitations_note: string;
}

export interface SupportingPassagePreview {
  evidence_id: number;
  paper_id: number;
  paper_title: string;
  field_name: string;
  page_number: number | null;
  passage: string;
}

export interface OpportunityResponse {
  id: number;
  title: string;
  category: string;
  reason_for_identification: string;
  supporting_paper_ids: number[];
  supporting_paper_titles: string[];
  supporting_evidence_ids: number[];
  supporting_passages: SupportingPassagePreview[];
  relevant_limitations: string[];
  suggested_direction: string;
  confidence: string;
  analysis_limitations: string;
  epistemic_type: EpistemicType;
  created_at: string;
}

export interface OpportunityDiscoveryResponse {
  papers_analyzed: number;
  total_opportunities: number;
  opportunities: OpportunityResponse[];
  corpus_scope_warning: string;
}

export interface GraphNode {
  id: string;
  label: string;
  node_type: 'paper' | 'methodology' | 'dataset' | 'algorithm' | 'topic';
  entity_id: number | null;
  degree: number;
  metadata: Record<string, unknown>;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  relationship_type: string;
  weight: number;
  rationale: string;
  epistemic_type: EpistemicType;
  shared_entities: string[];
}

export interface KnowledgeGraphResponse {
  nodes: GraphNode[];
  edges: GraphEdge[];
  stats: {
    total_nodes: number;
    total_edges: number;
    paper_count: number;
    entity_count: number;
    connected_components: number;
    density: number;
    backend: string;
  };
  epistemic_note: string;
}

export interface GraphNeighborhoodResponse {
  center_node: GraphNode;
  neighbors: GraphNode[];
  edges: GraphEdge[];
}

export interface SuggestionResponse {
  id: number;
  title: string;
  suggestion_type: string;
  research_question: string;
  rationale: string;
  proposed_methods: string[];
  proposed_datasets: string[];
  supporting_paper_ids: number[];
  supporting_paper_titles: string[];
  supporting_evidence_ids: number[];
  supporting_passages: SupportingPassagePreview[];
  confidence: string;
  requires_human_validation: boolean;
  epistemic_type: EpistemicType;
  created_at: string;
}

export interface SuggestionListResponse {
  papers_analyzed: number;
  total_suggestions: number;
  suggestions: SuggestionResponse[];
  epistemic_warning: string;
}
