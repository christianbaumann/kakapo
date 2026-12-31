// kakapo://open?url=<encodeURIComponent(address)>: a link that offers a project file to the editor.
// It is only ever a suggestion, and nothing here opens a connection. The same grammar is in
// desktop/src/main/share.ts and src/kakapo/share_link.py, and tests/share_links.json holds all three to it.
import Foundation

enum ShareLink {
    static let longest = 2048
    private static let escape = "%[0-9A-Fa-f]{2}"
    private static let link = "\\A(?i:kakapo)://(?i:open)/?\\?(?i:url)=((?:[A-Za-z0-9\\-_.!~*'()]|\(escape))+)\\z"
    // One plain grammar instead of a URL parser in each language, which would not all agree.
    private static let project = "\\A(?i:https)://[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?::443)?/"
        + "(?:[A-Za-z0-9\\-._~!$&'()*+,;=:@/]|\(escape))*(?<!/)\\.(?i:vsproj)"
        + "(?:\\?(?:[A-Za-z0-9\\-._~!$&'()*+,;=:@/?]|\(escape))*)?\\z"

    private static func plain(_ text: String) -> Bool { !text.isEmpty && text.utf8.allSatisfy { $0 > 32 && $0 < 127 } }

    private static func match(_ pattern: String, _ text: String) -> NSTextCheckingResult? {
        (try? NSRegularExpression(pattern: pattern))?.firstMatch(in: text, range: NSRange(text.startIndex..., in: text))
    }

    static func address(_ text: String) -> String? {
        guard text.utf8.count <= 3 * longest + 32, plain(text), let found = match(link, text),
              let range = Range(found.range(at: 1), in: text), let address = text[range].removingPercentEncoding,
              address.utf8.count <= longest, plain(address), match(project, address) != nil else { return nil }
        return address
    }

    /// What the page is opened with, encoded as encodeURIComponent does.
    static func fragment(_ address: String) -> String {
        let kept = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.!~*'()")
        return "#open=" + (address.addingPercentEncoding(withAllowedCharacters: kept) ?? "")
    }
}
