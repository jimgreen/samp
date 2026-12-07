"""SAMP 多格式数据导出引擎：支持 Excel 多工作表（.xlsx）与 Apache Parquet（.parquet）。

设计原则：
1. Excel (.xlsx)：优先使用 openpyxl 生成带样式、冻结首行、自动列宽的多工作表报表；
   若运行环境未安装 openpyxl，自动回退内置纯标准库 OOXML Zip 生成器，保证离线零依赖可用。
2. Parquet (.parquet)：优先使用 pyarrow；若未安装 pyarrow，自动回退内置纯标准库
   Apache Parquet v1（Thrift TCompactProtocol + PLAIN/RLE 列式编码）写入器，
   输出标准 PAR1 魔数文件，可被 PyArrow / DuckDB / Spark / Polars / Pandas 直接读取。
"""

from __future__ import annotations

import io
import math
import re
import struct
import zipfile
from datetime import datetime
from typing import Any, Iterable
from xml.sax.saxutils import escape as xml_escape

try:
    import openpyxl  # type: ignore
    from openpyxl.styles import Alignment, Font, PatternFill  # type: ignore
    from openpyxl.utils import get_column_letter  # type: ignore
except Exception:  # pragma: no cover - 离线无 openpyxl 兜底
    openpyxl = None  # type: ignore

try:
    import pyarrow as pa  # type: ignore
    import pyarrow.parquet as pq  # type: ignore
except Exception:  # pragma: no cover - 离线无 pyarrow 走纯 Python 写入器
    pa = None  # type: ignore
    pq = None  # type: ignore


def export_capabilities() -> dict[str, Any]:
    """返回当前环境支持的数据交换格式及底层引擎。"""
    return {
        "csv": {"available": True, "engine": "stdlib"},
        "xlsx": {"available": True, "engine": "openpyxl" if openpyxl is not None else "stdlib-ooxml"},
        "parquet": {"available": True, "engine": "pyarrow" if (pa is not None and pq is not None) else "stdlib-parquet-v1"},
    }


# ===================== 1. Excel 多工作表导出（.xlsx） =====================

_INVALID_SHEET_RE = re.compile(r"[\[\]:*?/\\]")


def _sanitize_sheet_name(raw: str, used: set[str]) -> str:
    base = _INVALID_SHEET_RE.sub("_", str(raw or "Sheet").strip()) or "Sheet"
    base = base[:31]
    cand = base
    idx = 2
    while cand.lower() in used:
        suffix = f"_{idx}"
        cand = f"{base[: 31 - len(suffix)]}{suffix}"
        idx += 1
    used.add(cand.lower())
    return cand


def _fmt_epoch(ts: Any) -> str:
    if ts is None or ts == "":
        return ""
    try:
        raw = int(ts)
        if raw >= 10**17:
            ms = raw // 1_000_000
            return datetime.fromtimestamp(ms / 1000.0).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        if raw >= 10**14:
            ms = raw // 1_000
            return datetime.fromtimestamp(ms / 1000.0).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        if raw >= 10**11:
            return datetime.fromtimestamp(raw / 1000.0).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        return datetime.fromtimestamp(raw).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


def _excel_col_name(idx_1based: int) -> str:
    out = []
    n = idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(65 + rem))
    return "".join(reversed(out))


def _build_xlsx_openpyxl(
    sheets: list[tuple[str, list[str], list[dict[str, Any]]]],
    summary_rows: list[tuple[str, Any]] | None = None,
) -> bytes:
    wb = openpyxl.Workbook()
    used_names: set[str] = set()
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Consolas", size=10)
    meta_key_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    meta_key_font = Font(name="Microsoft YaHei", size=10, bold=True, color="0F172A")
    first_ws = wb.active

    if summary_rows:
        ws_sum = first_ws
        ws_sum.title = _sanitize_sheet_name("概要_Summary", used_names)
        ws_sum.append(["项目 / Item", "值 / Value"])
        for cell in ws_sum[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(vertical="center")
        for k, v in summary_rows:
            ws_sum.append([k, "" if v is None else v])
            r_idx = ws_sum.max_row
            ws_sum.cell(row=r_idx, column=1).fill = meta_key_fill
            ws_sum.cell(row=r_idx, column=1).font = meta_key_font
            ws_sum.cell(row=r_idx, column=2).font = body_font
        ws_sum.freeze_panes = "A2"
        ws_sum.column_dimensions["A"].width = 24
        ws_sum.column_dimensions["B"].width = 52
        need_new = True
    else:
        need_new = False

    for raw_name, columns, rows in sheets:
        ws = wb.create_sheet() if need_new else first_ws
        need_new = True
        ws.title = _sanitize_sheet_name(raw_name, used_names)
        # 在 sample_time 后追加可读时间列 sample_time_str，方便 BI 与人工核对
        out_cols = list(columns)
        add_time_str = "sample_time" in out_cols and "sample_time_str" not in out_cols
        if add_time_str:
            pos = out_cols.index("sample_time") + 1
            out_cols.insert(pos, "sample_time_str")

        ws.append(out_cols)
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(vertical="center")

        col_widths = [max(10, min(36, len(str(c)) + 4)) for c in out_cols]
        for row in rows:
            vals = []
            for i, col in enumerate(out_cols):
                v = _fmt_epoch(row.get("sample_time")) if col == "sample_time_str" else row.get(col)
                if isinstance(v, float) and not math.isfinite(v):
                    v = None
                vals.append(v)
                if v is not None:
                    col_widths[i] = max(col_widths[i], min(38, len(str(v)) + 3))
            ws.append(vals)

        ws.freeze_panes = "A2"
        if out_cols:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(out_cols))}{max(1, ws.max_row)}"
        for i, w in enumerate(col_widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w

    if not sheets and not summary_rows:
        first_ws.title = "Empty"
        first_ws.append(["No Data"])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _build_xlsx_stdlib(
    sheets: list[tuple[str, list[str], list[dict[str, Any]]]],
    summary_rows: list[tuple[str, Any]] | None = None,
) -> bytes:
    """零第三方依赖的标准 OOXML (.xlsx) 兜底生成器（inlineStr + 数值类型）。"""
    used_names: set[str] = set()
    all_sheets: list[tuple[str, list[list[Any]]]] = []

    if summary_rows:
        s_rows = [["项目 / Item", "值 / Value"]]
        for k, v in summary_rows:
            s_rows.append([str(k), "" if v is None else v])
        all_sheets.append((_sanitize_sheet_name("概要_Summary", used_names), s_rows))

    for raw_name, columns, rows in sheets:
        out_cols = list(columns)
        if "sample_time" in out_cols and "sample_time_str" not in out_cols:
            out_cols.insert(out_cols.index("sample_time") + 1, "sample_time_str")
        grid: list[list[Any]] = [out_cols]
        for row in rows:
            grid.append(
                [
                    _fmt_epoch(row.get("sample_time")) if c == "sample_time_str" else row.get(c)
                    for c in out_cols
                ]
            )
        all_sheets.append((_sanitize_sheet_name(raw_name, used_names), grid))

    if not all_sheets:
        all_sheets.append(("Empty", [["No Data"]]))

    def _sheet_xml(grid: list[list[Any]]) -> str:
        lines = [
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>',
        ]
        for r_idx, row in enumerate(grid, start=1):
            cells_xml = []
            for c_idx, val in enumerate(row, start=1):
                if val is None:
                    continue
                ref = f"{_excel_col_name(c_idx)}{r_idx}"
                if isinstance(val, bool):
                    cells_xml.append(f'<c r="{ref}" t="b"><v>{1 if val else 0}</v></c>')
                elif isinstance(val, (int, float)) and math.isfinite(float(val)):
                    cells_xml.append(f'<c r="{ref}"><v>{val}</v></c>')
                else:
                    text = xml_escape(str(val))
                    cells_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>')
            lines.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')
        lines.append("</sheetData></worksheet>")
        return "".join(lines)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        ct_overrides = [
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
        ]
        wb_sheets = []
        wb_rels = [
            '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        ]
        for idx, (s_name, grid) in enumerate(all_sheets, start=1):
            zf.writestr(f"xl/worksheets/sheet{idx}.xml", _sheet_xml(grid).encode("utf-8"))
            ct_overrides.append(
                f'<Override PartName="/xl/worksheets/sheet{idx}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            wb_sheets.append(f'<sheet name="{xml_escape(s_name)}" sheetId="{idx}" r:id="rId{idx}"/>')
            wb_rels.append(
                f'<Relationship Id="rId{idx}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{idx}.xml"/>'
            )

        zf.writestr(
            "[Content_Types].xml",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                + "".join(ct_overrides)
                + "</Types>"
            ).encode("utf-8"),
        )
        zf.writestr(
            "_rels/.rels",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                "</Relationships>"
            ).encode("utf-8"),
        )
        zf.writestr(
            "xl/workbook.xml",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f'<sheets>{"".join(wb_sheets)}</sheets></workbook>'
            ).encode("utf-8"),
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(wb_rels)
                + "</Relationships>"
            ).encode("utf-8"),
        )
        zf.writestr(
            "xl/styles.xml",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<fonts count="1"><font><sz val="10"/><name val="Calibri"/></font></fonts>'
                '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
                '<borders count="1"><border/></borders>'
                '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
                "</styleSheet>"
            ).encode("utf-8"),
        )
    return buf.getvalue()


def build_xlsx_workbook(
    sheets: list[tuple[str, list[str], list[dict[str, Any]]]],
    summary_rows: list[tuple[str, Any]] | None = None,
    *,
    force_stdlib: bool = False,
) -> bytes:
    """构造多工作表 Excel (.xlsx) 二进制内容。"""
    if openpyxl is not None and not force_stdlib:
        return _build_xlsx_openpyxl(sheets, summary_rows)
    return _build_xlsx_stdlib(sheets, summary_rows)


# ===================== 2. Apache Parquet 导出（pyarrow 优先 + 纯标准库 Parquet v1 兜底） =====================

# Parquet Thrift Type / ConvertedType / Encoding / Compression / FieldRepetitionType 常量
_PQ_TYPE_INT64 = 2
_PQ_TYPE_DOUBLE = 5
_PQ_TYPE_BYTE_ARRAY = 6
_PQ_CONVERTED_UTF8 = 0
_PQ_REP_OPTIONAL = 1
_PQ_ENC_PLAIN = 0
_PQ_ENC_RLE = 3
_PQ_CODEC_UNCOMPRESSED = 0
_PQ_PAGE_DATA = 0

# Thrift TCompactProtocol 类型枚举
_CT_I32 = 5
_CT_I64 = 6
_CT_BINARY = 8
_CT_LIST = 9
_CT_STRUCT = 12


class _ThriftCompactWriter:
    """精简严格合规的 Apache Thrift TCompactProtocol 编码器。"""

    def __init__(self) -> None:
        self.buf = bytearray()
        self._last_field_stack: list[int] = [0]

    def _varint(self, n: int) -> None:
        while n >= 0x80:
            self.buf.append((n & 0x7F) | 0x80)
            n >>= 7
        self.buf.append(n & 0x7F)

    @staticmethod
    def _zigzag32(n: int) -> int:
        return ((n << 1) ^ (n >> 31)) & 0xFFFFFFFF

    @staticmethod
    def _zigzag64(n: int) -> int:
        return ((n << 1) ^ (n >> 63)) & 0xFFFFFFFFFFFFFFFF

    def _field_header(self, field_id: int, ctype: int) -> None:
        last = self._last_field_stack[-1]
        delta = field_id - last
        if 0 < delta <= 15:
            self.buf.append((delta << 4) | ctype)
        else:
            self.buf.append(ctype)
            self._varint(self._zigzag32(field_id))
        self._last_field_stack[-1] = field_id

    def begin_struct(self) -> None:
        self._last_field_stack.append(0)

    def end_struct(self) -> None:
        self.buf.append(0)  # STOP
        self._last_field_stack.pop()

    def write_i32_field(self, field_id: int, val: int) -> None:
        self._field_header(field_id, _CT_I32)
        self._varint(self._zigzag32(val))

    def write_i64_field(self, field_id: int, val: int) -> None:
        self._field_header(field_id, _CT_I64)
        self._varint(self._zigzag64(val))

    def write_str_field(self, field_id: int, text: str) -> None:
        raw = text.encode("utf-8")
        self._field_header(field_id, _CT_BINARY)
        self._varint(len(raw))
        self.buf.extend(raw)

    def write_struct_field(self, field_id: int, struct_bytes: bytes) -> None:
        self._field_header(field_id, _CT_STRUCT)
        self.buf.extend(struct_bytes)

    def write_list_header(self, field_id: int, elem_ctype: int, count: int) -> None:
        self._field_header(field_id, _CT_LIST)
        if count < 15:
            self.buf.append((count << 4) | elem_ctype)
        else:
            self.buf.append(0xF0 | elem_ctype)
            self._varint(count)

    def write_i32_list_field(self, field_id: int, items: list[int]) -> None:
        self.write_list_header(field_id, _CT_I32, len(items))
        for item in items:
            self._varint(self._zigzag32(item))

    def write_str_list_field(self, field_id: int, items: list[str]) -> None:
        self.write_list_header(field_id, _CT_BINARY, len(items))
        for item in items:
            raw = item.encode("utf-8")
            self._varint(len(raw))
            self.buf.extend(raw)

    def write_struct_list_field(self, field_id: int, structs: list[bytes]) -> None:
        self.write_list_header(field_id, _CT_STRUCT, len(structs))
        for s in structs:
            self.buf.extend(s)


def _encode_rle_def_levels(levels: list[int]) -> bytes:
    """对 max_definition_level=1（bit_width=1）的 0/1 序列做 Parquet RLE 编码（带 4 字节长度前缀）。"""
    if not levels:
        return struct.pack("<I", 0)
    rle = bytearray()
    i = 0
    n = len(levels)
    while i < n:
        val = levels[i]
        run_len = 1
        while i + run_len < n and levels[i + run_len] == val:
            run_len += 1
        # RLE header = (run_len << 1) | 0 (ULEB128)，后跟 1 字节值（bit_width=1 -> ceil(1/8)=1 字节）
        hdr = run_len << 1
        while hdr >= 0x80:
            rle.append((hdr & 0x7F) | 0x80)
            hdr >>= 7
        rle.append(hdr)
        rle.append(val & 0x01)
        i += run_len
    return struct.pack("<I", len(rle)) + bytes(rle)


def _infer_parquet_col_type(col: str, rows: list[dict[str, Any]], field_types: dict[str, str] | None) -> int:
    if col == "sample_time":
        return _PQ_TYPE_INT64
    if col == "row_key":
        return _PQ_TYPE_BYTE_ARRAY
    declared = str((field_types or {}).get(col) or "").upper()
    if declared.startswith("INT"):
        return _PQ_TYPE_INT64
    if any(declared.startswith(p) for p in ("REAL", "FLOA", "DOUB", "NUM", "DEC")):
        return _PQ_TYPE_DOUBLE
    if any(declared.startswith(p) for p in ("TEXT", "CHAR", "STR", "CLOB")):
        return _PQ_TYPE_BYTE_ARRAY

    has_int = False
    has_float = False
    for r in rows:
        v = r.get(col)
        if v is None or v == "":
            continue
        if isinstance(v, bool):
            has_int = True
        elif isinstance(v, int):
            has_int = True
        elif isinstance(v, float):
            if math.isfinite(v):
                has_float = True
        else:
            return _PQ_TYPE_BYTE_ARRAY
    if has_float:
        return _PQ_TYPE_DOUBLE
    if has_int:
        return _PQ_TYPE_INT64
    return _PQ_TYPE_BYTE_ARRAY


def _build_parquet_stdlib(
    columns: list[str],
    rows: list[dict[str, Any]],
    field_types: dict[str, str] | None = None,
) -> bytes:
    """纯标准库 Apache Parquet v1 写入器（Uncompressed PLAIN + RLE definition levels）。"""
    out = bytearray(b"PAR1")
    num_rows = len(rows)

    col_types = [(c, _infer_parquet_col_type(c, rows, field_types)) for c in columns]

    # 构造 SchemaElement 列表（root + 各列）
    schema_structs: list[bytes] = []
    w_root = _ThriftCompactWriter()
    w_root.begin_struct()
    w_root.write_str_field(4, "samp_schema")
    w_root.write_i32_field(5, len(col_types))
    w_root.end_struct()
    schema_structs.append(bytes(w_root.buf))

    for col_name, pq_type in col_types:
        w_el = _ThriftCompactWriter()
        w_el.begin_struct()
        w_el.write_i32_field(1, pq_type)
        w_el.write_i32_field(3, _PQ_REP_OPTIONAL)
        w_el.write_str_field(4, col_name)
        if pq_type == _PQ_TYPE_BYTE_ARRAY:
            w_el.write_i32_field(6, _PQ_CONVERTED_UTF8)
        w_el.end_struct()
        schema_structs.append(bytes(w_el.buf))

    # 写单个 RowGroup 的全部列块
    col_chunks_structs: list[bytes] = []
    total_rg_bytes = 0

    for col_name, pq_type in col_types:
        def_levels: list[int] = []
        values_buf = bytearray()
        for r in rows:
            v = r.get(col_name)
            if v is None:
                def_levels.append(0)
                continue
            if pq_type == _PQ_TYPE_INT64:
                try:
                    iv = int(v)
                except (TypeError, ValueError):
                    def_levels.append(0)
                    continue
                def_levels.append(1)
                values_buf.extend(struct.pack("<q", iv))
            elif pq_type == _PQ_TYPE_DOUBLE:
                try:
                    fv = float(v)
                    if not math.isfinite(fv):
                        def_levels.append(0)
                        continue
                except (TypeError, ValueError):
                    def_levels.append(0)
                    continue
                def_levels.append(1)
                values_buf.extend(struct.pack("<d", fv))
            else:
                raw_s = str(v).encode("utf-8")
                def_levels.append(1)
                values_buf.extend(struct.pack("<I", len(raw_s)))
                values_buf.extend(raw_s)

        page_payload = _encode_rle_def_levels(def_levels) + bytes(values_buf)

        # DataPageHeader
        w_dph = _ThriftCompactWriter()
        w_dph.begin_struct()
        w_dph.write_i32_field(1, num_rows)
        w_dph.write_i32_field(2, _PQ_ENC_PLAIN)
        w_dph.write_i32_field(3, _PQ_ENC_RLE)
        w_dph.write_i32_field(4, _PQ_ENC_RLE)
        w_dph.end_struct()

        # PageHeader
        w_ph = _ThriftCompactWriter()
        w_ph.begin_struct()
        w_ph.write_i32_field(1, _PQ_PAGE_DATA)
        w_ph.write_i32_field(2, len(page_payload))
        w_ph.write_i32_field(3, len(page_payload))
        w_ph.write_struct_field(5, bytes(w_dph.buf))
        w_ph.end_struct()

        page_offset = len(out)
        page_bytes = bytes(w_ph.buf) + page_payload
        out.extend(page_bytes)
        chunk_size = len(page_bytes)
        total_rg_bytes += chunk_size

        # ColumnMetaData
        w_cm = _ThriftCompactWriter()
        w_cm.begin_struct()
        w_cm.write_i32_field(1, pq_type)
        w_cm.write_i32_list_field(2, [_PQ_ENC_RLE, _PQ_ENC_PLAIN])
        w_cm.write_str_list_field(3, [col_name])
        w_cm.write_i32_field(4, _PQ_CODEC_UNCOMPRESSED)
        w_cm.write_i64_field(5, num_rows)
        w_cm.write_i64_field(6, chunk_size)
        w_cm.write_i64_field(7, chunk_size)
        w_cm.write_i64_field(9, page_offset)
        w_cm.end_struct()

        # ColumnChunk
        w_cc = _ThriftCompactWriter()
        w_cc.begin_struct()
        w_cc.write_i64_field(2, page_offset)
        w_cc.write_struct_field(3, bytes(w_cm.buf))
        w_cc.end_struct()
        col_chunks_structs.append(bytes(w_cc.buf))

    # RowGroup
    row_groups_structs: list[bytes] = []
    if col_chunks_structs:
        w_rg = _ThriftCompactWriter()
        w_rg.begin_struct()
        w_rg.write_struct_list_field(1, col_chunks_structs)
        w_rg.write_i64_field(2, total_rg_bytes)
        w_rg.write_i64_field(3, num_rows)
        w_rg.end_struct()
        row_groups_structs.append(bytes(w_rg.buf))

    # FileMetaData
    w_fm = _ThriftCompactWriter()
    w_fm.begin_struct()
    w_fm.write_i32_field(1, 1)  # version = 1
    w_fm.write_struct_list_field(2, schema_structs)
    w_fm.write_i64_field(3, num_rows)
    w_fm.write_struct_list_field(4, row_groups_structs)
    w_fm.write_str_field(6, "SAMP-Parquet/0.2.0")
    w_fm.end_struct()

    footer = bytes(w_fm.buf)
    out.extend(footer)
    out.extend(struct.pack("<I", len(footer)))
    out.extend(b"PAR1")
    return bytes(out)


def build_parquet_bytes(
    columns: list[str],
    rows: Iterable[dict[str, Any]],
    field_types: dict[str, str] | None = None,
    *,
    force_stdlib: bool = False,
) -> bytes:
    """将查询结果序列化为标准 Apache Parquet (.parquet) 字节流。"""
    row_list = list(rows)
    if pa is not None and pq is not None and not force_stdlib:
        data_dict: dict[str, list[Any]] = {c: [r.get(c) for r in row_list] for c in columns}
        table = pa.table(data_dict)
        buf = io.BytesIO()
        pq.write_table(table, buf, compression="snappy")
        return buf.getvalue()
    return _build_parquet_stdlib(columns, row_list, field_types)
