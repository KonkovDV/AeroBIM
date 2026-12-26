"""BCF 3.0 XML report exporter (experimental).

Converts a ``ValidationReport`` into a BCF 3.0 ZIP archive following the
buildingSMART BCF-XML 3.0 schema.

Key differences from BCF 2.1 (implemented in bcf_report_exporter.py):

* ``bcf.version`` VersionId = ``"3.0"``, DetailedVersion = ``"3.0"``.
* ``markup.bcf`` root element is ``<Markup>`` with no XML namespace.
* Per official ``markup.xsd`` (release_3_0): ``Markup`` contains only
  ``Header?`` and ``Topic``; ``Comments`` and ``Viewpoints`` are *children of
  Topic* (they moved inside Topic in 3.0); ``ReferenceLinks`` and ``Labels``
  are wrapper elements (``ReferenceLink*`` / ``Label*``); ``Header`` wraps
  ``Files/File``.
* ``Topic`` sequence: ReferenceLinks?, Title, Priority?, Index?, Labels?,
  CreationDate, CreationAuthor, ModifiedDate?, ModifiedAuthor?, …,
  Description?, …, Comments?, Viewpoints?.
* ``viewpoint.bcfv`` root element is ``VisualizationInfo`` with ``Guid``
  attribute; Components order per 3.0 XSD is Selection?, Visibility?, Coloring?
  (camera choice is required).
* ``bcf.version`` (release_3_0) allows only the ``VersionId`` attribute —
  no ``DetailedVersion`` child.
* Root ``extensions.xml`` (extensions.xsd) declares the project vocabularies
  actually used by emitted topics (TopicTypes / TopicStatuses / Priorities /
  TopicLabels), so consumers (e.g. BIMcollab BCF 3.0 import) resolve
  ``Priority`` and labels against a predefined list instead of free text.

Clash topics are exported in deterministic triage order (band → severity
metric → pair key; see ``domain.clash_triage``) with ``Priority`` from the
triage band.

The exporter is intentionally minimal and experimental.  It is not a full BCF 3.0
implementation (BCF API and document references are out of scope). Root
``extensions.xml`` is emitted from topic vocabularies in use. Not CDE-ready BCF.

Public API:
    export_bcf3(report: ValidationReport, *, review_events=None) -> bytes
"""

from __future__ import annotations

import hashlib
import io
import uuid
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from xml.etree.ElementTree import Element, SubElement, tostring

from aerobim.domain.clash_triage import TriagedClash, triage_clash_results
from aerobim.domain.models import (
    FindingCategory,
    ReviewEvent,
    Severity,
    ValidationIssue,
    ValidationReport,
)
from aerobim.domain.review_projection import (
    bcf_hitl_overlay,
    effective_text_for_issue,
    issue_is_rejected,
)
from aerobim.infrastructure.adapters.bcf_report_exporter import bcf_topic_zip_dir

_BCF30_VERSION = "3.0"


def _stable_uuid(seed: str) -> str:
    digest = hashlib.sha256(f"aerobim:bcf3:{seed}".encode()).hexdigest()
    return str(uuid.UUID(digest[:32]))


@dataclass(frozen=True)
class _Bcf3CommentPayload:
    guid: str
    date: str
    author: str
    text: str


@dataclass(frozen=True)
class _Bcf3TopicPayload:
    topic_guid: str
    viewpoint_guid: str
    title: str
    description: str
    creation_date: str
    creation_author: str
    reference_links: tuple[str, ...]
    selected_guids: tuple[str, ...]
    topic_type: str
    topic_status: str = "Open"
    labels: tuple[str, ...] = ()
    priority: str | None = None
    topic_index: int | None = None
    modified_date: str | None = None
    modified_author: str | None = None
    comments: tuple[_Bcf3CommentPayload, ...] = ()
    color_hex: str | None = None


def _severity_color_hex(severity: Severity) -> str:
    if severity == Severity.ERROR:
        return "DC2626"
    if severity == Severity.WARNING:
        return "D97706"
    return "2563EB"


def _triage_band_color_hex(band_value: str) -> str:
    normalized = band_value.strip().lower()
    if normalized == "critical":
        return "DC2626"
    if normalized == "major":
        return "D97706"
    return "2563EB"


def export_bcf3(
    report: ValidationReport,
    *,
    review_events: Sequence[ReviewEvent] | None = None,
) -> bytes:
    """Return a BCF 3.0 ZIP archive as raw bytes."""
    buf = io.BytesIO()

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bcf.version", _bcf3_version_xml())

        topics = _collect_topics(report, review_events=review_events)
        if topics:
            zf.writestr("extensions.xml", _extensions_xml(topics))
        seen_dirs: set[str] = set()
        for topic in topics:
            topic_dir = bcf_topic_zip_dir(topic.topic_guid)
            if topic_dir in seen_dirs:
                continue
            seen_dirs.add(topic_dir)
            zf.writestr(f"{topic_dir}/", "")
            zf.writestr(f"{topic_dir}/markup.bcf", _build_markup3(topic))
            if topic.selected_guids:
                zf.writestr(
                    f"{topic_dir}/viewpoint.bcfv",
                    _build_viewpoint3(topic),
                )

    return buf.getvalue()


def _bcf3_version_xml() -> str:
    # version.xsd (release_3_0): only the required VersionId attribute.
    root = Element("Version", VersionId=_BCF30_VERSION)
    return _to_xml_str(root)


def _extensions_xml(topics: list[_Bcf3TopicPayload]) -> str:
    """Build root extensions.xml (extensions.xsd) from vocabularies in use.

    Deterministic: values are sorted and de-duplicated so identical reports
    produce byte-identical archives.
    """

    root = Element("Extensions")
    vocabularies: tuple[tuple[str, str, tuple[str, ...]], ...] = (
        ("TopicTypes", "TopicType", tuple(sorted({t.topic_type for t in topics}))),
        ("TopicStatuses", "TopicStatus", tuple(sorted({t.topic_status for t in topics}))),
        (
            "Priorities",
            "Priority",
            tuple(sorted({t.priority for t in topics if t.priority})),
        ),
        (
            "TopicLabels",
            "TopicLabel",
            tuple(sorted({label for t in topics for label in t.labels})),
        ),
    )
    for wrapper_name, item_name, values in vocabularies:
        if not values:
            continue
        wrapper = SubElement(root, wrapper_name)
        for value in values:
            SubElement(wrapper, item_name).text = value
    return _to_xml_str(root)


def _collect_topics(
    report: ValidationReport,
    *,
    review_events: Sequence[ReviewEvent] | None = None,
) -> list[_Bcf3TopicPayload]:
    topics: list[_Bcf3TopicPayload] = []

    for issue in report.issues:
        if not _should_export(issue):
            continue
        if issue_is_rejected(issue, review_events):
            continue

        reference_links = tuple(
            link
            for link in (issue.element_guid, issue.target_ref, *(issue.evidence_refs or ()))
            if link
        )
        from aerobim.domain.advisory_origin import resolve_issue_origin
        from aerobim.domain.ifc_globalid import is_valid_ifc_global_id

        guid_candidates: list[str] = []
        if issue.element_guid and issue.element_guid.strip():
            guid_candidates.append(issue.element_guid.strip())
        for ref in issue.evidence_refs or ():
            if not isinstance(ref, str):
                continue
            candidate = ref.removeprefix("ifc:guid:").strip() if ref.startswith("ifc:guid:") else ""
            if candidate and is_valid_ifc_global_id(candidate) and candidate not in guid_candidates:
                guid_candidates.append(candidate)
        selected_guids: tuple[str, ...] = tuple(guid_candidates)
        rule_upper = (issue.rule_id or "").upper()
        is_mep = rule_upper.startswith("AEROBIM-MEP-")
        is_template_or_unverified = (
            rule_upper
            in {
                "AEROBIM-MEP-TEMPLATE",
                "AEROBIM-MEP-UNCLASSIFIED",
                "AEROBIM-MEP-FINDING",
            }
            or issue.severity != Severity.ERROR
        )
        if is_mep:
            topic_type = (
                "Clash"
                if rule_upper == "AEROBIM-MEP-FORBIDDEN" and not is_template_or_unverified
                else "Comment"
            )
            mep_guids = tuple(
                ref
                for ref in (issue.evidence_refs or ())
                if isinstance(ref, str)
                and is_valid_ifc_global_id(ref)
                and not ref.startswith(("mep:", "claim_boundary:"))
            )
            if mep_guids:
                selected_guids = mep_guids
        else:
            topic_type = "Error" if issue.severity == Severity.ERROR else "Warning"
        base = (
            effective_text_for_issue(issue, review_events)
            if review_events
            else (issue.message or "")
        )
        resolved_origin = resolve_issue_origin(issue)
        extras = [
            line
            for line in (
                f"finding_id={issue.finding_id}" if issue.finding_id else None,
                f"origin={resolved_origin}",
            )
            if line
        ]
        description = f"{base}\n\n" + "\n".join(extras) if extras else base
        seed = issue.finding_id or f"{issue.rule_id}|{issue.element_guid}|{issue.target_ref}"
        hitl = bcf_hitl_overlay(issue, review_events)
        hitl_comments = tuple(
            _Bcf3CommentPayload(
                guid=_stable_uuid(f"comment:{item.event_id}"),
                date=item.date,
                author=item.author,
                text=item.text,
            )
            for item in hitl.comments
        )
        topics.append(
            _Bcf3TopicPayload(
                topic_guid=_stable_uuid(f"topic:{seed}"),
                viewpoint_guid=_stable_uuid(f"viewpoint:{seed}"),
                title=issue.rule_id or "Validation Issue",
                description=description,
                creation_date=report.created_at,
                creation_author="aerobim-backend",
                reference_links=reference_links,
                selected_guids=selected_guids,
                topic_type=topic_type,
                topic_status=hitl.topic_status,
                modified_date=hitl.modified_date or report.created_at,
                modified_author=hitl.modified_author or "aerobim-backend",
                comments=hitl_comments,
                color_hex=_severity_color_hex(issue.severity),
            )
        )

    for item in triage_clash_results(report.clash_results).items:
        topics.append(_clash_topic(report, item))

    return topics


def _should_export(issue: ValidationIssue) -> bool:
    if issue.severity == Severity.ERROR:
        return True
    rule_id = (issue.rule_id or "").upper()
    if rule_id.startswith("AEROBIM-MEP-"):
        return True
    if issue.severity != Severity.WARNING:
        return False
    if rule_id in {
        "AEROBIM-MARK-COUNT",
        "AEROBIM-MARK-AMBIGUOUS",
        "AEROBIM-MARK-NOT-CHECKED",
        "AEROBIM-DOC-UNREAD",
        "AEROBIM-DOC-PARTIAL",
        "AEROBIM-CLAUSE-NOT-CHECKED",
    }:
        return True
    return issue.category == FindingCategory.CROSS_DOCUMENT and rule_id.startswith("OPENREBAR-")


def _clash_topic(
    report: ValidationReport,
    item: TriagedClash,
) -> _Bcf3TopicPayload:
    clash = item.clash
    pair_a, pair_b = item.pair_key
    # Pair-key seed keeps topic GUIDs stable across engine output reorderings.
    seed = f"clash:{pair_a}|{pair_b}|{clash.clash_type}"
    return _Bcf3TopicPayload(
        topic_guid=_stable_uuid(f"topic:{seed}"),
        viewpoint_guid=_stable_uuid(f"viewpoint:{seed}"),
        title=f"Clash {item.rank}: {clash.clash_type} [{item.band.value}]",
        description=(
            f"{clash.description}. "
            f"Distance: {clash.distance:.6f} m. "
            f"Elements: {clash.element_a_guid}, {clash.element_b_guid}.\n\n"
            f"triage:{item.rationale}\n"
            f"triage:duplicates_merged={item.duplicates_merged}"
        ),
        creation_date=report.created_at,
        creation_author="aerobim-backend",
        reference_links=(clash.element_a_guid, clash.element_b_guid),
        selected_guids=(clash.element_a_guid, clash.element_b_guid),
        topic_type="Clash",
        labels=(
            "origin:deterministic",
            "category:spatial",
            f"triage:band={item.band.value}",
        ),
        priority=item.band.value.capitalize(),
        topic_index=item.rank,
        color_hex=_triage_band_color_hex(item.band.value),
    )


def _build_markup3(topic: _Bcf3TopicPayload) -> str:
    """Build BCF 3.0 markup.bcf XML per official markup.xsd (release_3_0)."""
    root = Element("Markup")

    # Header/Files/File wrappers; include Filename so viewers know the source artifact.
    header = SubElement(root, "Header")
    files = SubElement(header, "Files")
    file_node = SubElement(files, "File", IsExternal="true")
    SubElement(file_node, "Filename").text = (
        topic.reference_links[0][:255] if topic.reference_links else "package"
    )
    SubElement(file_node, "Date").text = topic.creation_date

    topic_node = SubElement(
        root,
        "Topic",
        Guid=topic.topic_guid,
        TopicType=topic.topic_type,
        TopicStatus=topic.topic_status,
    )
    non_blank_links = [link for link in topic.reference_links if link and link.strip()]
    if non_blank_links:
        reference_links = SubElement(topic_node, "ReferenceLinks")
        for link in non_blank_links:
            SubElement(reference_links, "ReferenceLink").text = link
    title_text = (topic.title or "Validation Issue").strip() or "Validation Issue"
    SubElement(topic_node, "Title").text = title_text
    if topic.priority and topic.priority.strip():
        SubElement(topic_node, "Priority").text = topic.priority.strip()
    if topic.topic_index is not None:
        SubElement(topic_node, "Index").text = str(topic.topic_index)
    non_blank_labels = [label for label in topic.labels if label and label.strip()]
    if non_blank_labels:
        labels_node = SubElement(topic_node, "Labels")
        for label in non_blank_labels:
            SubElement(labels_node, "Label").text = label.strip()
    SubElement(topic_node, "CreationDate").text = topic.creation_date
    SubElement(topic_node, "CreationAuthor").text = topic.creation_author
    SubElement(topic_node, "ModifiedDate").text = topic.modified_date or topic.creation_date
    SubElement(topic_node, "ModifiedAuthor").text = topic.modified_author or topic.creation_author
    if topic.description and topic.description.strip():
        SubElement(topic_node, "Description").text = topic.description

    # BCF 3.0: Comments and Viewpoints are children of Topic (moved in 3.0).
    comments_node = SubElement(topic_node, "Comments")
    for comment in topic.comments:
        if not comment.text or not comment.text.strip():
            continue
        comment_el = SubElement(comments_node, "Comment", Guid=comment.guid)
        SubElement(comment_el, "Date").text = comment.date
        SubElement(comment_el, "Author").text = comment.author
        SubElement(comment_el, "Comment").text = comment.text
    if topic.selected_guids:
        viewpoints = SubElement(topic_node, "Viewpoints")
        vp = SubElement(viewpoints, "ViewPoint", Guid=topic.viewpoint_guid)
        SubElement(vp, "Viewpoint").text = "viewpoint.bcfv"
        SubElement(vp, "Index").text = "0"

    return _to_xml_str(root)


def _build_viewpoint3(topic: _Bcf3TopicPayload) -> str:
    """Build BCF 3.0 viewpoint.bcfv XML per official visinfo.xsd (release_3_0)."""
    root = Element("VisualizationInfo", Guid=topic.viewpoint_guid)

    # visinfo.xsd (release_3_0) Components order: Selection?, Visibility?, Coloring?.
    components = SubElement(root, "Components")
    if topic.selected_guids:
        selection = SubElement(components, "Selection")
        for ifc_guid in topic.selected_guids:
            SubElement(selection, "Component", IfcGuid=ifc_guid)
    SubElement(components, "Visibility", DefaultVisibility="true")
    if topic.selected_guids and topic.color_hex:
        coloring = SubElement(components, "Coloring")
        color_node = SubElement(coloring, "Color", Color=topic.color_hex)
        color_components = SubElement(color_node, "Components")
        for ifc_guid in topic.selected_guids:
            SubElement(color_components, "Component", IfcGuid=ifc_guid)

    # Camera choice is required in 3.0; OrthogonalCamera requires AspectRatio.
    camera = SubElement(root, "OrthogonalCamera")
    _vector(camera, "CameraViewPoint", 10.0, 10.0, 10.0)
    _vector(camera, "CameraDirection", -0.577350269, -0.577350269, -0.577350269)
    # Orthogonal to (-1,-1,-1)/sqrt(3): (-1,-1,2)/sqrt(6).
    _vector(camera, "CameraUpVector", -0.40824829, -0.40824829, 0.81649658)
    SubElement(camera, "ViewToWorldScale").text = "10.0"
    SubElement(camera, "AspectRatio").text = "1.7777777777777777"

    SubElement(root, "ClippingPlanes")
    return _to_xml_str(root)


def _vector(parent: Element, name: str, x: float, y: float, z: float) -> None:
    node = SubElement(parent, name)
    SubElement(node, "X").text = str(x)
    SubElement(node, "Y").text = str(y)
    SubElement(node, "Z").text = str(z)


def _to_xml_str(element: Element) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(element, encoding="unicode")
