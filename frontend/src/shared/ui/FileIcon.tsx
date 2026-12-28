type FileKind = "pdf" | "hwp" | "doc" | "xls" | "ppt" | "zip" | "img" | "other";

interface FileIconSpec {
  kind: FileKind;
  label: string;
  bg: string;
  fg: string;
}

const IMAGE_EXTS = new Set(["PNG", "JPG", "JPEG", "WEBP", "GIF", "BMP", "SVG", "HEIC", "TIF", "TIFF"]);
const ZIP_EXTS = new Set(["ZIP", "7Z", "RAR", "TAR", "GZ", "BZ2", "ALZ", "EGG"]);
const DOC_EXTS = new Set(["DOC", "DOCX", "RTF", "ODT"]);
const XLS_EXTS = new Set(["XLS", "XLSX", "CSV", "ODS"]);
const PPT_EXTS = new Set(["PPT", "PPTX", "ODP", "KEY"]);

/** 파일 확장자나 파일 이름에서 문서 종류와 tokens.css 기반 색 쌍을 고른다. */
function resolveFileIconSpec(ext?: string, filename?: string): FileIconSpec {
  const fromName = filename?.match(/\.([a-z0-9]{2,6})$/i)?.[1] ?? "";
  const raw = (ext || fromName).toUpperCase().replace(/^\./, "").trim();

  if (raw === "PDF") {
    return {
      kind: "pdf",
      label: "PDF",
      bg: "var(--file-pdf-bg)",
      fg: "var(--file-pdf-fg)",
    };
  }
  if (raw === "HWP" || raw === "HWPX") {
    return {
      kind: "hwp",
      label: "HWP",
      bg: "var(--file-hwp-bg)",
      fg: "var(--file-hwp-fg)",
    };
  }
  if (DOC_EXTS.has(raw)) {
    return {
      kind: "doc",
      label: "DOC",
      bg: "var(--file-doc-bg)",
      fg: "var(--file-doc-fg)",
    };
  }
  if (XLS_EXTS.has(raw)) {
    return {
      kind: "xls",
      label: "XLS",
      bg: "var(--file-xls-bg)",
      fg: "var(--file-xls-fg)",
    };
  }
  if (PPT_EXTS.has(raw)) {
    return {
      kind: "ppt",
      label: "PPT",
      bg: "var(--file-ppt-bg)",
      fg: "var(--file-ppt-fg)",
    };
  }
  if (ZIP_EXTS.has(raw)) {
    return {
      kind: "zip",
      label: "ZIP",
      bg: "var(--file-zip-bg)",
      fg: "var(--file-zip-fg)",
    };
  }
  if (IMAGE_EXTS.has(raw)) {
    return {
      kind: "img",
      label: "IMG",
      bg: "var(--file-img-bg)",
      fg: "var(--file-img-fg)",
    };
  }
  return {
    kind: "other",
    label: /^[A-Z0-9]{2,3}$/.test(raw) ? raw : "",
    bg: "var(--color-bg-layer-fill-pressed)",
    fg: "var(--color-fg-neutral-muted)",
  };
}

/**
 * 접힌 모서리 문서 아이콘.
 * 한글(HWP·HWPX)을 포함한 모든 첨부 형식을 한 모양으로 맞추고, 파일 이름이 이미 읽히므로 장식(aria-hidden)으로 둔다.
 */
export function FileIcon({
  ext,
  filename,
  size = 32,
  className = "",
}: {
  ext?: string;
  filename?: string;
  size?: 24 | 32;
  className?: string;
}) {
  const { label, bg, fg } = resolveFileIconSpec(ext, filename);
  const border = `color-mix(in srgb, ${fg} 28%, transparent)`;
  const foldBg = `color-mix(in srgb, ${fg} 16%, ${bg})`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      focusable="false"
      className={`shrink-0 ${className}`}
    >
      <path
        d="M6.5 2.5H20L27.5 10V27.5C27.5 28.6046 26.6046 29.5 25.5 29.5H6.5C5.39543 29.5 4.5 28.6046 4.5 27.5V4.5C4.5 3.39543 5.39543 2.5 6.5 2.5Z"
        fill={bg}
        stroke={border}
        strokeWidth="1.25"
        strokeLinejoin="round"
      />
      <path
        d="M20 2.5V8.5C20 9.32843 20.6716 10 21.5 10H27.5L20 2.5Z"
        fill={foldBg}
        stroke={border}
        strokeWidth="1.25"
        strokeLinejoin="round"
      />
      {label ? (
        <>
          <rect x="8.5" y="8.5" width="8" height="1.75" rx="0.875" fill={fg} opacity="0.28" />
          <rect x="8.5" y="12" width="5.5" height="1.75" rx="0.875" fill={fg} opacity="0.28" />
          <text
            x="16"
            y="24"
            textAnchor="middle"
            fill={fg}
            fontSize="8.5"
            fontWeight="800"
            letterSpacing="-0.03em"
            fontFamily="var(--font-sans)"
          >
            {label}
          </text>
        </>
      ) : (
        <>
          <rect x="8.5" y="13" width="15" height="1.8" rx="0.9" fill={fg} opacity="0.55" />
          <rect x="8.5" y="17.5" width="15" height="1.8" rx="0.9" fill={fg} opacity="0.55" />
          <rect x="8.5" y="22" width="9.5" height="1.8" rx="0.9" fill={fg} opacity="0.55" />
        </>
      )}
    </svg>
  );
}
