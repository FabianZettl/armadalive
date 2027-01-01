import QtQuick
import QtQuick.Pdf

// A PDF guide in Qt's own PDF viewer, opened at the page where you stopped. Not every system has the module: Guides.qml then
// falls back to ManualImages.qml.
PdfMultiPageView {
    id: view
    property int page: currentPage
    property int startPage: 0
    function open(url, at) {
        startPage = at
        doc.source = url
    }
    document: PdfDocument {
        id: doc
        onStatusChanged: if (doc.status === PdfDocument.Ready && view.startPage > 0) Qt.callLater(() => view.goToPage(Math.min(view.startPage, doc.pageCount - 1)))
    }
}
