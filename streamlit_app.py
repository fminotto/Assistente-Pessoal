import streamlit as st
import json
from lambda_function import process_text_input
from local_chat import format_response

st.title("Assistente Pessoal - Teste via Streamlit")

st.markdown("Use esta interface para testar a interpretação de comandos. Funciona como o chat local, mas em uma app web.")

message = st.text_area("Digite a mensagem do usuário", placeholder="Ex.: Agende uma reunião amanhã às 16:00")

if st.button("Enviar"):
    if not message.strip():
        st.error("Digite uma mensagem antes de enviar.")
    else:
        with st.spinner("Processando..."):
            try:
                parsed = process_text_input(message.strip())
                response_text = format_response(parsed)
                st.success("Mensagem processada com sucesso!")
                st.subheader("Resposta:")
                st.text(response_text)
                st.subheader("JSON Parseado:")
                st.json(parsed)
            except Exception as e:
                st.error(f"Erro ao processar: {str(e)}")
                st.json({"action": "error", "details": {"message": str(e)}})

st.markdown("---")
st.markdown("**Notas:**")
st.markdown("- Certifique-se de que a chave da OpenAI está configurada no `.env`.")
st.markdown("- Para deploy na AWS, use Streamlit Cloud ou EC2 com `streamlit run streamlit_app.py`.")