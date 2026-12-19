import { useRef, useState } from 'react';
import { ImageUp } from 'lucide-react';
import { api, ApiError } from '../api/client';
import { ReportView } from '../components/ReportView';
import { StatusPill } from '../components/RiskBadge';
import type { AnalysisResponse } from '../types/api';

interface ScreenshotCheckProps {
  saveHistory: boolean;
  onResult: (res: AnalysisResponse) => void;
}

export function ScreenshotCheck({ saveHistory, onResult }: ScreenshotCheckProps) {
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [ocrLoading, setOcrLoading] = useState(false);
  const [analyzeLoading, setAnalyzeLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [extractedText, setExtractedText] = useState('');
  const [ocrMeta, setOcrMeta] = useState<{ status: string; confidence: number | null; lineCount: number; width: number | null; height: number | null } | null>(null);
  const [includeRep, setIncludeRep] = useState(false);
  const [result, setResult] = useState<AnalysisResponse | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const pickFile = (picked: File | null) => {
    setError(null);
    setOcrMeta(null);
    setExtractedText('');
    setResult(null);
    if (!picked) {
      setFile(null);
      return;
    }
    if (!['image/png', 'image/jpeg'].includes(picked.type) && !/\.(png|jpe?g)$/i.test(picked.name)) {
      setError('Only PNG and JPEG screenshots are supported.');
      setFile(null);
      return;
    }
    if (picked.size > 10 * 1024 * 1024) {
      setError('File exceeds the 10 MB limit.');
      setFile(null);
      return;
    }
    setFile(picked);
  };

  const handleExtract = async () => {
    if (!file) {
      setError('Select a PNG or JPEG screenshot first.');
      return;
    }
    setOcrLoading(true);
    setError(null);
    setResult(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('analyse_after_ocr', 'false');
      fd.append('save_history', 'false');
      const res = await api.analyzeScreenshot(fd);
      const ocr = res.ocr_result;
      setOcrMeta({
        status: ocr?.status ?? 'unavailable',
        confidence: ocr?.avg_confidence ?? null,
        lineCount: ocr?.line_count ?? 0,
        width: ocr?.image_width ?? null,
        height: ocr?.image_height ?? null,
      });
      setExtractedText(ocr?.extracted_text ?? '');
      if (ocr?.error_message) {
        setError(ocr.error_message);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Screenshot upload failed.');
    } finally {
      setOcrLoading(false);
    }
  };

  const handleAnalyzeText = async () => {
    if (!extractedText.trim()) {
      setError('No text available to analyze. You can edit or type the corrected screenshot text above.');
      return;
    }
    setAnalyzeLoading(true);
    setError(null);
    try {
      const res = await api.analyzeCombined({
        message_text: extractedText.trim(),
        urls: [],
        extract_urls_from_message: true,
        ocr_origin: true,
        include_reputation: includeRep,
        save_history: saveHistory,
      });
      setResult(res);
      onResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Analysis of OCR text failed.');
    } finally {
      setAnalyzeLoading(false);
    }
  };

  const handleRunOneStep = async () => {
    if (!file) {
      setError('Select a PNG or JPEG screenshot first.');
      return;
    }
    setAnalyzeLoading(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('analyse_after_ocr', 'true');
      fd.append('include_reputation', String(includeRep));
      fd.append('save_history', String(saveHistory));
      const res = await api.analyzeScreenshot(fd);
      const ocr = res.ocr_result;
      if (ocr) {
        setOcrMeta({
          status: ocr.status,
          confidence: ocr.avg_confidence,
          lineCount: ocr.line_count,
          width: ocr.image_width,
          height: ocr.image_height,
        });
        setExtractedText(ocr.extracted_text);
      }
      setResult(res);
      onResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Screenshot analysis failed.');
    } finally {
      setAnalyzeLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="pg-panel p-6 sm:p-8">
        <h1 className="flex items-center gap-2.5 text-[22px] font-semibold tracking-[-0.015em] text-pg-text">
          <ImageUp className="h-5 w-5" strokeWidth={1.7} />
          Screenshot OCR Analysis
        </h1>
        <p className="mt-1 text-[14px] text-pg-muted">
          Extracts text locally using PaddleOCR, lets you verify or fix recognition errors before scoring, and forwards text plus URLs to the same analysis models. Uploaded bytes are deleted immediately after processing.
        </p>

        {/* Dropzone */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            pickFile(e.dataTransfer.files[0] ?? null);
          }}
          className={`mt-5 flex flex-col items-center justify-center rounded-row border-2 border-dashed px-6 py-10 text-center transition ${
            dragOver ? 'border-black bg-pg-subtle' : 'border-pg-border bg-pg-card'
          }`}
        >
          <ImageUp className="h-7 w-7 text-pg-muted" strokeWidth={1.5} />
          <p className="mt-2.5 text-[14.5px] font-medium text-pg-text">
            {file ? `${file.name} (${(file.size / 1024).toFixed(1)} KB)` : 'Drop a PNG or JPEG screenshot here'}
          </p>
          <p className="mt-1 text-[12.5px] text-pg-muted">
            Accepted: PNG / JPG only · Max 10 MB · Max 4096 × 4096 px · File signature verified before OCR
          </p>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept="image/png,image/jpeg"
              onChange={(e) => pickFile(e.target.files?.[0] ?? null)}
              className="sr-only"
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="h-9 rounded-md border border-pg-border bg-white px-4 text-[13px] font-medium text-pg-text hover:bg-pg-subtle"
            >
              Browse image
            </button>
            {file && (
              <>
                <button
                  type="button"
                  onClick={handleExtract}
                  disabled={ocrLoading || analyzeLoading}
                  className="h-9 rounded-md border border-[#1E1E1E] bg-white px-4 text-[13px] font-medium text-pg-text hover:bg-pg-subtle disabled:opacity-50"
                >
                  {ocrLoading ? 'Extracting text…' : 'Step 1: Extract & Review'}
                </button>
                <button
                  type="button"
                  onClick={handleRunOneStep}
                  disabled={ocrLoading || analyzeLoading}
                  className="h-9 rounded-md bg-black px-4 text-[13px] font-medium text-white hover:bg-[#2a2a2a] disabled:opacity-50"
                >
                  {analyzeLoading ? 'Running OCR & models…' : 'Extract & Analyze Now'}
                </button>
              </>
            )}
          </div>
        </div>

        <label className="mt-3 inline-flex cursor-pointer items-center gap-2 text-[13px] text-pg-body">
          <input
            type="checkbox"
            checked={includeRep}
            onChange={(e) => setIncludeRep(e.target.checked)}
            className="h-4 w-4 accent-black"
          />
          Check external reputation for URLs extracted from screenshot (when configured)
        </label>

        {error && (
          <div role="alert" className="mt-4 rounded-row border border-[#E5B8B8] bg-pg-high-bg px-3.5 py-2.5 text-[13px] text-pg-high">
            {error}
          </div>
        )}

        {/* Editable OCR preview */}
        {ocrMeta && (
          <div className="mt-5 rounded-row border border-pg-border bg-white p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-[14.5px] font-semibold text-pg-text">Extracted Text Review</h2>
                <p className="text-[12px] text-pg-muted">
                  {ocrMeta.lineCount} line(s) detected
                  {ocrMeta.confidence !== null ? ` · Avg confidence ${(ocrMeta.confidence * 100).toFixed(1)}%` : ''}
                  {ocrMeta.width && ocrMeta.height ? ` · ${ocrMeta.width}×${ocrMeta.height} px` : ''}
                  {' · Original image bytes discarded'}
                </p>
              </div>
              <StatusPill status={ocrMeta.status} />
            </div>
            <p className="text-[12px] text-pg-medium">
              Review and correct any OCR typos below before running classification. Downstream evidence stays tagged as image-originated.
            </p>
            <textarea
              rows={6}
              value={extractedText}
              onChange={(e) => setExtractedText(e.target.value)}
              aria-label="Edit extracted screenshot text"
              className="w-full rounded-md border border-pg-border bg-pg-card p-3 text-[13.5px] text-pg-text"
            />
            <div className="flex justify-end">
              <button
                type="button"
                onClick={handleAnalyzeText}
                disabled={analyzeLoading}
                className="h-10 rounded-md bg-black px-5 text-[13.5px] font-medium text-white hover:bg-[#2a2a2a] disabled:opacity-50"
              >
                {analyzeLoading ? 'Analyzing extracted text…' : 'Step 2: Analyze Extracted Text'}
              </button>
            </div>
          </div>
        )}
      </section>

      {result && (
        <section className="pg-panel p-6 sm:p-8" aria-label="Screenshot analysis result">
          <ReportView report={result} />
        </section>
      )}
    </div>
  );
}
