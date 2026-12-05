# BankVision source and model-rights review

Reviewed 2026-12-05. No images or model weights were downloaded.

## 30 user-provided candidates

`sources.csv` preserves image IDs 01–30 and the submitted direct URLs. The publisher/photo copyright and permissions were not independently established from the URLs; every row stays `license=unknown`, `reuse_status=pending_rights`, `download_status=not_attempted`, and `review_status=pending`. Visual approval does not convey reuse permission. In particular, the URL being directly fetchable would not itself authorize use. Do not move any of these into `demo_safe/` until the rights holder and any privacy/personality requirements are cleared.

## Alternative sources investigated

- **Wikimedia Commons**: individually licensed images can be reused under their per-file terms, but category membership alone grants no license. `alternative_sources.csv` records two Hong Kong Bank of China interiors, each CC BY-SA 4.0 and attributed to its Commons file page, plus one Kolkata outdoor bank queue licensed CC BY 3.0 (also GFDL 1.2+). The Commons page for the queue includes a personality-rights warning. These are *license-screened candidates*, not approved demo assets. Verify attribution/ShareAlike obligations and local consent/privacy requirements; redact identifiable faces only after review. We deliberately did not download them.
- **Mendeley 6328bpwjcc v1**: its dataset page says CC BY 4.0 and describes six months of direct queue observations at an anonymized bank branch (DOI `10.17632/6328bpwjcc.1`), not a bankvision photo corpus. It may be evaluated separately as research data after inspecting its files, provenance and privacy; it is not added to the image manifest or operational system.
- **USP Imagens**: the requested collection is discoverable under its `agencia-bancaria` editorial. Terms/reuse permission for individual photos were not verifiable in this review; do not download until USP grants or documents permission.

## Model code and checkpoint licensing

- **Ultralytics YOLO26**: official licensing page describes AGPL-3.0 community terms and an Enterprise license for private/commercial products, SaaS, APIs and embedded edge deployments. OportunIA is intended for a bank-facing product, so YOLO26 and its default weights are blocked for proprietary deployment absent legal approval that the project will comply with AGPL or an applicable Enterprise agreement. Exporting to ONNX does not by itself remove upstream license obligations. No weights were fetched.
- **YOLOX**: the official Megvii repository code declares Apache-2.0; that alone does not establish the license/provenance of a particular release checkpoint. Upstream issues specifically ask about checkpoint redistribution rights. Therefore the suggested `.onnx` release URLs remain pending rights/integrity review; no model files were downloaded and no inference benchmark exists yet. Before choosing YOLOX, verify the exact release asset's license and checksum with upstream.
- **ByteTrack**: upstream repository declares MIT for tracker code. Use only short-lived IDs in local memory; do not enable ReID or persist IDs. This does not resolve detector-weight licensing.

## Sources

- [Mendeley dataset 6328bpwjcc v1](https://data.mendeley.com/datasets/6328bpwjcc/1)
- [USP agency-banking editorial](https://imagens.usp.br/editorias/lugares-categorias/agencia-bancaria/)
- [Wikimedia Commons interior image A](https://commons.wikimedia.org/wiki/File:HK_Sheung_Wan_BOChina_branch_hall_interior_waiting_queue_zone_n_TV_set_July_2016_DSC.jpg)
- [Wikimedia Commons interior image B](https://commons.wikimedia.org/wiki/File:HK_%E4%B8%8A%E7%92%B0_Sheung_Wan_%E4%B8%AD%E5%9C%8B%E9%8A%80%E8%A1%8C_Bank_of_China_lobby_interior_VIP_service_counters_n_TV_set_monitor_n_queue_ticket_machine_Feb_2017_IX1.jpg)
- [Wikimedia Commons bank queue image](https://commons.wikimedia.org/wiki/File:Queue_at_Bank_to_Exchange_INR_500_and_1000_Notes_-_Salt_Lake_City_-_Kolkata_2016-11-10_02103.jpg)
- [Ultralytics licensing](https://www.ultralytics.com/license), [YOLO26 docs](https://docs.ultralytics.com/models/yolo26/), [ONNX export docs](https://docs.ultralytics.com/integrations/onnx/)
- [YOLOX repository/license](https://github.com/Megvii-BaseDetection/YOLOX), [checkpoint licensing question](https://github.com/Megvii-BaseDetection/YOLOX/issues/1915)
- [FoundationVision ByteTrack/license](https://github.com/FoundationVision/ByteTrack)
