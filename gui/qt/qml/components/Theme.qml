pragma Singleton
import QtQuick

// Same palette as gui/ui_theme.py so both UIs look alike.
QtObject {
    readonly property color appBg: "#111318"
    readonly property color sidebar: "#171A21"
    readonly property color surface: "#1B1F27"
    readonly property color surfaceAlt: "#20252F"
    readonly property color surfaceHover: "#292F3A"
    readonly property color input: "#14171D"
    readonly property color border: "#303744"
    readonly property color text: "#F2F5F9"
    readonly property color muted: "#9AA4B2"
    readonly property color accent: "#3B82F6"
    readonly property color accentHover: "#2563EB"
    readonly property color success: "#22A06B"
    readonly property color successHover: "#1A7F55"
    readonly property color danger: "#D84A4A"
    readonly property color dangerHover: "#B83C3C"
    readonly property color cyan: "#1595B6"
    readonly property color cyanHover: "#117A8B"
    readonly property color warning: "#E6A23C"

    readonly property int pagePad: 18
    readonly property int radius: 14
    readonly property int radiusSmall: 10
    readonly property int controlHeight: 36

    // Segoe UI for Latin text; Windows falls back to Leelawadee UI for Thai.
    readonly property var fontFamilies: ["Segoe UI", "Leelawadee UI", "Tahoma"]
    readonly property string fontFamily: "Segoe UI"
    readonly property string monoFamily: "Consolas"
    readonly property int titleSize: 24
    readonly property int sectionSize: 16
    readonly property int boldSize: 14
    readonly property int bodySize: 13
    readonly property int smallSize: 12

    function styleColor(style) {
        switch (style) {
        case "success": case "green": return success
        case "danger": case "red": return "#FF7B72"
        case "warning": case "amber": return warning
        case "blue": return "#6CB6FF"
        case "muted": return muted
        default: return text
        }
    }
    function styleBackground(style) {
        switch (style) {
        case "green": case "success": case "ready": return "#24452F"
        case "red": case "danger": case "error": return "#542B2B"
        case "amber": case "warning": return "#4A3A16"
        case "blue": case "running": return "#153C5C"
        default: return "#2A2F3A"
        }
    }
    function styleForeground(style) {
        switch (style) {
        case "green": case "success": case "ready": return "#6BD58C"
        case "red": case "danger": case "error": return "#FF7B72"
        case "amber": case "warning": return "#F2C66D"
        case "blue": case "running": return "#6CB6FF"
        default: return muted
        }
    }
}
