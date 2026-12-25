# Model Benchmark Report

| Model | State | Resume | Track | Batch (s) | Tok/s | Accepted | Size | Processor | Rejections |
| :--- | :--- | :--- | :--- | ---: | ---: | :---: | :--- | :--- | :--- |
| qwen2.5:3b | cold | real_resume_python | python | 16.92 | 70.9 | 4/5 | 2.2 GB | 100% GPU | `{"guard": 2}` |
| qwen2.5:3b | cold | normal_ai_ds | ai_data_science | 15.56 | 70.7 | 2/5 | 2.2 GB | 100% GPU | `{"verification": 2, "duplicate": 1}` |
| qwen2.5:3b | cold | ai_llm_on_python | python | 14.89 | 71.3 | 1/5 | 2.2 GB | 100% GPU | `{"verification": 1, "duplicate": 3}` |
| qwen2.5:3b | warm | real_resume_python | python | 15.76 | 71.2 | 1/5 | 2.2 GB | 100% GPU | `{"verification": 3, "duplicate": 1}` |
| qwen2.5:3b | warm | normal_ai_ds | ai_data_science | 13.71 | 70.3 | 3/5 | 2.2 GB | 100% GPU | `{"verification": 1, "duplicate": 1}` |
| qwen2.5:3b | warm | ai_llm_on_python | python | 14.05 | 70.0 | 1/5 | 2.2 GB | 100% GPU | `{"verification": 1, "duplicate": 3}` |
