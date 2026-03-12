"""
Element Selector v2.1

Handles the improved selector schema that now includes:
  aria_label, data_id, role, tag_name, text_content
alongside the original xpath/css/id/name/class fields.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class ElementSelectors:
    # Primary stable selectors
    aria_label: Optional[str]  = None
    name_attr:  Optional[str]  = None
    data_id:    Optional[str]  = None
    element_id: Optional[str]  = None
    role:       Optional[str]  = None
    # Generated composite selectors
    xpath:        Optional[str] = None
    css_selector: Optional[str] = None
    dom_path:     Optional[str] = None
    # Supplementary
    element_class: Optional[str] = None
    text_content:  Optional[str] = None
    tag_name:      Optional[str] = None

    def to_dict(self) -> Dict[str, Optional[str]]:
        return {
            "id":           self.element_id,
            "aria_label":   self.aria_label,
            "name":         self.name_attr,
            "data_id":      self.data_id,
            "role":         self.role,
            "xpath":        self.xpath,
            "css_selector": self.css_selector,
            "dom_path":     self.dom_path,
            "class":        self.element_class,
            "text_content": self.text_content,
            "tag_name":     self.tag_name,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ElementSelectors":
        return cls(
            element_id    = data.get("id"),
            aria_label    = data.get("aria_label"),
            name_attr     = data.get("name"),
            data_id       = data.get("data_id"),
            role          = data.get("role"),
            xpath         = data.get("xpath"),
            css_selector  = data.get("css_selector"),
            dom_path      = data.get("dom_path"),
            element_class = data.get("class"),
            text_content  = data.get("text_content"),
            tag_name      = data.get("tag_name"),
        )


class ElementSelector:
    """
    Selector generation (Python-side).

    The browser extension now generates selectors with its own smart logic;
    this class is mainly used when processing payloads that arrive via the
    webhook (old-style, without the new fields) and for the executor's
    find_element logic.
    """

    SELECTOR_PRIORITY = [
        "id", "aria_label", "name", "data_id", "css_selector", "xpath", "class"
    ]

    def generate_selectors(
        self,
        tag_name: str,
        attributes: Dict[str, str],
        text_content: str,
        dom_path: str,
    ) -> ElementSelectors:
        sel = ElementSelectors()
        sel.tag_name = tag_name
        sel.text_content = text_content
        sel.dom_path = dom_path

        # Pull from attributes dict (sent by extension)
        raw_id = attributes.get("id") or None
        sel.element_id    = raw_id if raw_id and not self._is_dynamic_id(raw_id) else None
        sel.aria_label    = attributes.get("aria_label") or attributes.get("aria-label") or None
        sel.name_attr     = attributes.get("name") or None
        sel.data_id       = attributes.get("data_id") or attributes.get("data-id") or None
        sel.role          = attributes.get("role") or None
        sel.element_class = self._filter_stable_classes(attributes.get("class") or "")
        sel.xpath         = attributes.get("xpath") or self._gen_xpath(
            tag_name, attributes, text_content)
        sel.css_selector  = attributes.get("css_selector") or self._gen_css(
            tag_name, sel.element_id, sel.aria_label, sel.name_attr, sel.element_class)
        return sel

    @staticmethod
    def _is_dynamic_id(id_val: str) -> bool:
        import re
        if not id_val:
            return False
        # Hex hash suffix: item_278ff396, root-56
        if re.search(r'[-_][0-9a-f]{5,}$', id_val, re.I):
            return True
        # Pure numeric suffix container: container-55, list-57
        if re.search(r'(container|root|list|item|node|popup|layer|callout)[-_]\d+$', id_val, re.I):
            return True
        return False

    @staticmethod
    def _filter_stable_classes(class_str: str) -> Optional[str]:
        import re
        if not class_str:
            return None
        stable = [
            c for c in class_str.split()
            if c and not re.search(r'_[0-9a-f]{5,}$', c, re.I)
        ]
        return " ".join(stable[:3]) if stable else None

    def _gen_xpath(self, tag: str, attrs: Dict, text: str) -> str:
        eid = attrs.get("id", "")
        if eid and not self._is_dynamic_id(eid):
            return f'//{tag}[@id="{eid}"]'
        ariaLbl = attrs.get("aria_label") or attrs.get("aria-label", "")
        if ariaLbl:
            return f'//{tag}[@aria-label="{ariaLbl}"]'
        name = attrs.get("name", "")
        if name:
            return f'//{tag}[@name="{name}"]'
        if text and tag in ("button", "a", "li", "span"):
            safe = text[:40].replace('"', '\\"')
            return f'//{tag}[contains(normalize-space(.), "{safe}")]'
        return f"//{tag}"

    def _gen_css(self, tag: str, eid, aria, name, cls) -> str:
        import re
        if eid:
            return f"#{eid}"
        if aria:
            return f'{tag}[aria-label="{aria}"]'
        if name:
            return f'{tag}[name="{name}"]'
        if cls:
            first = cls.split()[0]
            return f"{tag}.{first}"
        return tag

    @staticmethod
    def parse_extension_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse the webhook payload sent by content.js.
        Handles both the new-style payload (with aria_label, data_id, role)
        and the old-style payload for backward compatibility.
        """
        selectors = payload.get("selectors", {})
        return {
            "tag_name":       payload.get("tag_name", ""),
            "selectors":      selectors,
            "text_content":   payload.get("text_content", ""),
            "bounding_rect":  payload.get("bounding_rect", {}),
            "page_url":       payload.get("page_url", ""),
            "input_label":    payload.get("input_label"),
            "input_type":     payload.get("input_type", "text"),
            "options":        payload.get("options", []),
            "selected_option": payload.get("selected_option"),
            "mode":           payload.get("mode", "click"),
            "rerecord_node_id": payload.get("rerecord_node_id"),
            # New fields propagated from selectors dict
            "aria_label":     selectors.get("aria_label"),
            "data_id":        selectors.get("data_id"),
            "role":           selectors.get("role"),
        }