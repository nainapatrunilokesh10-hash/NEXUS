import { useEffect, useRef, useState } from 'react';
import { api } from '../api';

interface SelectedImage {
  id: string;
  file: File;
  previewUrl: string;
}

interface Props {
  onPaperAdded: () => Promise<void>;
  onNavigatePapers: () => void;
}

export function PdfGeneratorView({ onPaperAdded, onNavigatePapers }: Props) {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [images, setImages] = useState<SelectedImage[]>([]);
  const [pageSize, setPageSize] = useState<'a4' | 'letter' | 'original'>('a4');
  const [orientation, setOrientation] = useState<'auto' | 'portrait' | 'landscape'>('auto');
  const [outputFilename, setOutputFilename] = useState('generated-document.pdf');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Clean up object URLs on unmount
  useEffect(() => {
    return () => {
      images.forEach((img) => URL.revokeObjectURL(img.previewUrl));
    };
  }, []);

  function addFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    setError(null);
    setSuccess(null);
    const accepted: SelectedImage[] = [];
    Array.from(fileList).forEach((file) => {
      if (!file.type.startsWith('image/')) return;
      accepted.push({
        id: `${file.name}-${file.size}-${Date.now()}-${Math.random()}`,
        file,
        previewUrl: URL.createObjectURL(file),
      });
    });
    if (accepted.length === 0) {
      setError('Please select valid image files (PNG, JPEG, WEBP, BMP, TIFF, or GIF).');
      return;
    }
    setImages((prev) => [...prev, ...accepted]);
    if (fileRef.current) fileRef.current.value = '';
  }

  function removeImage(id: string) {
    setImages((prev) => {
      const target = prev.find((img) => img.id === id);
      if (target) URL.revokeObjectURL(target.previewUrl);
      return prev.filter((img) => img.id !== id);
    });
  }

  function moveImage(index: number, delta: number) {
    setImages((prev) => {
      const nextIndex = index + delta;
      if (nextIndex < 0 || nextIndex >= prev.length) return prev;
      const copy = [...prev];
      const [item] = copy.splice(index, 1);
      copy.splice(nextIndex, 0, item);
      return copy;
    });
  }

  function clearAll() {
    images.forEach((img) => URL.revokeObjectURL(img.previewUrl));
    setImages([]);
    setError(null);
    setSuccess(null);
  }

  async function handleGenerate(downloadOnly: boolean) {
    if (images.length === 0) return;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const result = await api.generatePdfFromImages(
        images.map((item) => item.file),
        { pageSize, orientation, outputFilename },
      );

      if (downloadOnly) {
        const url = URL.createObjectURL(result.blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = result.filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
        setSuccess(
          `Generated "${result.filename}" (${result.pageCount} page${result.pageCount === 1 ? '' : 's'}, ${(result.blob.size / 1024).toFixed(1)} KB) and started download.`,
        );
      } else {
        const pdfFile = new File([result.blob], result.filename, { type: 'application/pdf' });
        const uploadRes = await api.uploadPapers([pdfFile]);
        await onPaperAdded();
        const firstOutcome = uploadRes.results[0];
        setSuccess(
          `Generated "${result.filename}" (${result.pageCount} page${result.pageCount === 1 ? '' : 's'}) and sent to Paper Library: ${firstOutcome?.outcome || 'uploaded'} — ${firstOutcome?.message || 'processed.'}`,
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'PDF generation failed.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>PDF Generator (Photos → PDF)</h2>
          <p>
            Convert one or more photos into a single multi-page PDF using FastAPI + Pillow,
            reorder pages, download instantly, or send directly into your Paper Library.
          </p>
        </div>
        <div className="row">
          {images.length > 0 && (
            <button className="btn" disabled={busy} onClick={clearAll}>
              Clear Photos
            </button>
          )}
          <button
            className="btn btn-primary"
            disabled={busy}
            onClick={() => fileRef.current?.click()}
          >
            Add Photos
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {success && (
        <div className="alert alert-success">
          <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
            <span>{success}</span>
            <button className="btn btn-sm" onClick={onNavigatePapers}>
              Open Paper Library
            </button>
          </div>
        </div>
      )}

      <div className="card">
        <input
          ref={fileRef}
          type="file"
          accept="image/png,image/jpeg,image/webp,image/bmp,image/tiff,image/gif"
          multiple
          hidden
          onChange={(e) => addFiles(e.target.files)}
        />
        <div
          className="upload-zone"
          onClick={() => fileRef.current?.click()}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            addFiles(e.dataTransfer.files);
          }}
        >
          <strong>Drop photos here or click to select images</strong>
          <div className="muted small" style={{ marginTop: 6 }}>
            Supports PNG, JPEG, WEBP, BMP, TIFF, and GIF. Auto-rotates mobile photos and flattens transparency onto white pages.
          </div>
        </div>

        <div className="grid-3" style={{ marginTop: 16 }}>
          <div>
            <label className="small muted" style={{ display: 'block', marginBottom: 4 }}>
              Output PDF Filename
            </label>
            <input
              className="input"
              value={outputFilename}
              onChange={(e) => setOutputFilename(e.target.value)}
              placeholder="generated-document.pdf"
            />
          </div>
          <div>
            <label className="small muted" style={{ display: 'block', marginBottom: 4 }}>
              Page Size
            </label>
            <select
              className="select"
              value={pageSize}
              onChange={(e) => setPageSize(e.target.value as 'a4' | 'letter' | 'original')}
            >
              <option value="a4">A4 (210 × 297 mm)</option>
              <option value="letter">US Letter (8.5 × 11 in)</option>
              <option value="original">Original Image Size</option>
            </select>
          </div>
          <div>
            <label className="small muted" style={{ display: 'block', marginBottom: 4 }}>
              Orientation
            </label>
            <select
              className="select"
              value={orientation}
              onChange={(e) => setOrientation(e.target.value as 'auto' | 'portrait' | 'landscape')}
              disabled={pageSize === 'original'}
            >
              <option value="auto">Auto (match each photo)</option>
              <option value="portrait">Portrait</option>
              <option value="landscape">Landscape</option>
            </select>
          </div>
        </div>

        <div className="row" style={{ marginTop: 16, gap: 10, flexWrap: 'wrap' }}>
          <button
            className="btn btn-primary"
            disabled={images.length === 0 || busy}
            onClick={() => handleGenerate(true)}
          >
            {busy ? 'Generating PDF...' : `Generate & Download PDF (${images.length} photo${images.length === 1 ? '' : 's'})`}
          </button>
          <button
            className="btn"
            disabled={images.length === 0 || busy}
            onClick={() => handleGenerate(false)}
          >
            Generate &amp; Send to Paper Library
          </button>
        </div>
      </div>

      <div className="card">
        <h3>Selected Pages ({images.length})</h3>
        {images.length === 0 ? (
          <div className="empty-state">No photos selected yet. Add one or more images above to build your PDF.</div>
        ) : (
          <div className="grid-3">
            {images.map((item, idx) => (
              <div key={item.id} className="stat-card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <span className="badge badge-neutral">Page {idx + 1}</span>
                  <span className="muted small">{(item.file.size / 1024).toFixed(1)} KB</span>
                </div>
                <div
                  style={{
                    width: '100%',
                    height: 150,
                    background: '#f8fafc',
                    borderRadius: 8,
                    overflow: 'hidden',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <img
                    src={item.previewUrl}
                    alt={item.file.name}
                    style={{ maxWidth: '100%', maxHeight: '100%', objectFit: 'contain' }}
                  />
                </div>
                <div className="small" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={item.file.name}>
                  {item.file.name}
                </div>
                <div className="row" style={{ gap: 6 }}>
                  <button
                    className="btn btn-sm"
                    disabled={idx === 0 || busy}
                    onClick={() => moveImage(idx, -1)}
                    title="Move page earlier"
                  >
                    ↑
                  </button>
                  <button
                    className="btn btn-sm"
                    disabled={idx === images.length - 1 || busy}
                    onClick={() => moveImage(idx, 1)}
                    title="Move page later"
                  >
                    ↓
                  </button>
                  <button
                    className="btn btn-sm btn-danger"
                    style={{ marginLeft: 'auto' }}
                    disabled={busy}
                    onClick={() => removeImage(item.id)}
                  >
                    Remove
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
