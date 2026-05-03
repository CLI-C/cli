# Mock ERP

`mock_erp/index.html` is a lightweight AP posting page for Yingdao RPA UI automation practice.

## Quick Start

Use any static server from `F:\RPA`:

```powershell
python -m http.server 8877
```

Open:

`http://127.0.0.1:8877/mock_erp/index.html`

## Notes

- All RPA selectors should use element `id`.
- Posting records are saved to browser `localStorage`.
- This is test-only data and not a real ERP workflow.

