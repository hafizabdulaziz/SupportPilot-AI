PS C:\Users\ABDUL AZIZ\OneDrive\Desktop\n8n> Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -Method GET

models                                                                                                                                                    
------                                                                                                                                                    
{@{name=llama3.2:1b-instruct-q4_K_M; model=llama3.2:1b-instruct-q4_K_M; modified_at=2026-07-25T21:37:18.0524913+05:00; size=807709787; digest=22bc6b92e...


PS C:\Users\ABDUL AZIZ\OneDrive\Desktop\n8n> ollama serve
Error: listen tcp 127.0.0.1:11434: bind: Only one usage of each socket address (protocol/network address/port) is normally permitted.
PS C:\Users\ABDUL AZIZ\OneDrive\Desktop\n8n> curl.exe http://localhost:11434
Ollama is running
PS C:\Users\ABDUL AZIZ\OneDrive\Desktop\n8n> 

 cd backend

python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000


npm run dev