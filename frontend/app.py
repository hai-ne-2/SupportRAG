"""Giao diện SupportRAG local: mọi thao tác với KB đều đi qua HTTP API."""

from __future__ import annotations

import streamlit as st

from frontend.api_client import BackendError, MeetingAPIClient, api_base_url
from frontend.state import clear_history, history_for, record_answer, select_kb


SUGGESTIONS = (
    "Ai đề xuất PostgreSQL và khi nào nhóm chính thức lựa chọn?",
    "PgBouncer được phê duyệt cho môi trường nào, vào ngày nào?",
    "Nhóm đã quyết định triển khai Redis cho demo chưa?",
)
METHOD_LABELS = {"hybrid": "Hybrid RRF", "reranker": "Hybrid + Cross-Encoder"}


def _show_answer(response: dict) -> None:
    st.markdown(response["answer"])
    if response.get("insufficient_information"):
        st.info("Hệ thống cho biết tài liệu hiện có chưa đủ bằng chứng để trả lời chắc chắn.")
    citations = response["citations"]
    if not citations:
        if response.get("insufficient_information"):
            st.caption("Không có nguồn được trích dẫn vì context chưa đủ để trả lời.")
        else:
            st.warning("Câu trả lời không kèm citation. Hãy kiểm tra lại nguồn trước khi sử dụng.")
    else:
        st.caption(f"Nguồn tham khảo: {len(citations)} đoạn trích")
        for citation in citations:
            pages = citation.get("page_numbers") or []
            page_label = f" · trang {', '.join(map(str, pages))}" if pages else ""
            with st.expander(f"📄 {citation['source_path']}{page_label}"):
                st.caption(f"Chunk ID: {citation['chunk_id']}")
                st.code(citation["text"], language=None, wrap_lines=True)
    with st.expander("Các đoạn đã truy xuất"):
        for chunk in response["retrieved_chunks"]:
            st.caption(f"#{chunk.get('rank', '?')} · {chunk.get('source_path', '?')} · {chunk.get('chunk_id', '?')}")
            st.code(chunk.get("text", ""), language=None, wrap_lines=True)
    retrieval = response.get("retrieval_time_ms")
    generation = response.get("generation_time_ms")
    total = response.get("total_time_ms")
    if all(isinstance(value, (int, float)) for value in (retrieval, generation, total)):
        st.caption(f"Retrieval {retrieval:.0f} ms · Generation {generation:.0f} ms · Tổng {total:.0f} ms")
    if response.get("context_truncated"):
        st.caption("Một phần context đã được rút gọn để phù hợp giới hạn prompt.")


def _sidebar(client: MeetingAPIClient, kbs: list[dict]) -> tuple[dict | None, str]:
    st.sidebar.header("Knowledge Bases")
    by_id = {item["kb_id"]: item for item in kbs}
    ids = sorted(by_id)
    if ids:
        pending = st.session_state.pop("pending_select_kb", None)
        if pending in by_id:
            st.session_state["kb_picker"] = pending
        if st.session_state.get("kb_picker") not in by_id:
            st.session_state["kb_picker"] = "meeting_full" if "meeting_full" in by_id else ids[0]
        kb_id = st.sidebar.selectbox(
            "Chọn Knowledge Base", ids, key="kb_picker",
            format_func=lambda value: f"{value} · {by_id[value]['status']}",
        )
        select_kb(st.session_state, kb_id)
        kb = by_id[kb_id]
        st.sidebar.caption(f"Trạng thái: **{kb['status']}** · {len(kb['documents'])} tài liệu")
        if kb.get("error"):
            st.sidebar.warning(f"Mã lỗi xử lý: {kb['error']}")
        with st.sidebar.expander("Tài liệu trong KB"):
            if not kb["documents"]:
                st.caption("Chưa có tài liệu.")
            for document in kb["documents"]:
                st.write(f"• {document['name']} ({document['size_bytes']:,} bytes)")
    else:
        kb = None
        st.sidebar.info("Chưa có Knowledge Base. Hãy tạo một KB mới.")

    with st.sidebar.expander("Tạo Knowledge Base mới"):
        with st.form("create_kb_form", clear_on_submit=True):
            new_id = st.text_input("KB ID", placeholder="hop_du_an", help="Bắt đầu bằng chữ thường; dùng a-z, 0-9, _ hoặc -.")
            create = st.form_submit_button("Tạo KB")
        if create:
            try:
                with st.spinner("Đang tạo Knowledge Base..."):
                    created = client.create_kb(new_id.strip())
                st.session_state["pending_select_kb"] = created["kb_id"]
                st.rerun()
            except BackendError as error:
                st.error(str(error))

    method = st.sidebar.radio("Cách tìm bằng chứng", list(METHOD_LABELS),
                              format_func=METHOD_LABELS.get, index=0)
    st.sidebar.caption("Hybrid là mặc định. Reranker có thể chậm hơn trên CPU.")

    if kb is not None and kb["managed"] and kb["kb_id"] != "meeting_full":
        with st.sidebar.expander("Upload tài liệu", expanded=kb["status"] == "CREATED"):
            if kb["status"] in ("READY", "BUILDING"):
                st.info("KB đã sẵn sàng hoặc đang build; không thể upload thêm.")
            else:
                with st.form(f"upload_form_{kb['kb_id']}", clear_on_submit=True):
                    uploads = st.file_uploader("PDF, TXT hoặc Markdown", type=["pdf", "txt", "md"],
                                               accept_multiple_files=True, key=f"files_{kb['kb_id']}")
                    submit = st.form_submit_button("Upload")
                if submit:
                    try:
                        with st.spinner("Đang kiểm tra và upload tài liệu..."):
                            client.upload(kb["kb_id"], [(file.name, file.getvalue()) for file in (uploads or [])])
                        st.rerun()
                    except BackendError as error:
                        st.error(str(error))
        if kb["status"] in ("UPLOADED", "FAILED") and kb["documents"]:
            if st.sidebar.button("Build Knowledge Base", type="primary", key=f"build_{kb['kb_id']}"):
                try:
                    with st.spinner("Đang chia đoạn và tạo embedding trên CPU. Vui lòng chờ..."):
                        client.build(kb["kb_id"])
                    st.rerun()
                except BackendError as error:
                    st.error(str(error))
    elif kb is not None and not kb["managed"]:
        st.sidebar.caption("KB mẫu chỉ đọc; tạo KB mới để upload tài liệu của bạn.")
    return kb, method


def main() -> None:
    st.set_page_config(page_title="SupportRAG", page_icon="📚", layout="wide")
    st.title("SupportRAG")
    st.caption("Hỏi đáp trên tài liệu của bạn, kèm nguồn cho từng câu trả lời.")
    try:
        client = MeetingAPIClient(api_base_url())
    except ValueError:
        st.error("Địa chỉ FastAPI chưa hợp lệ. Kiểm tra SUPPORTRAG_API_BASE_URL.")
        st.stop()
    try:
        try:
            client.health()
            kbs = client.list_kbs()
        except BackendError as error:
            st.error(str(error))
            st.info("Khởi động FastAPI trước khi mở SupportRAG.")
            st.stop()
        kb, method = _sidebar(client, kbs)
        if kb is None:
            st.info("Tạo hoặc chọn Knowledge Base để bắt đầu.")
            return
        kb_id = kb["kb_id"]
        if st.sidebar.button("Xóa lịch sử chat của KB này", key=f"clear_{kb_id}"):
            clear_history(st.session_state, kb_id)
            st.rerun()
        st.subheader(kb_id)
        if kb["status"] != "READY":
            st.info(f"KB đang ở trạng thái {kb['status']}. Upload tài liệu và build trước khi đặt câu hỏi.")
            return
        history = history_for(st.session_state, kb_id)
        for item in history:
            with st.chat_message(item["role"]):
                if item["role"] == "assistant":
                    _show_answer(item["response"])
                else:
                    st.markdown(item["content"])
        suggested = None
        if kb_id == "meeting_full" and not history:
            st.caption("Câu hỏi gợi ý cho KB mẫu meeting_full")
            for index, (column, question) in enumerate(zip(st.columns(3), SUGGESTIONS, strict=True)):
                with column:
                    if st.button(question, key=f"suggest_{index}"):
                        suggested = question
        prompt = st.chat_input("Đặt câu hỏi về tài liệu trong Knowledge Base...") or suggested
        if prompt and not st.session_state.get("answer_in_flight", False):
            st.session_state["answer_in_flight"] = True
            try:
                with st.spinner("Đang tìm bằng chứng và tạo câu trả lời..."):
                    response = client.answer(kb_id, prompt, method, top_k=5)
                record_answer(st.session_state, kb_id, prompt, response)
                st.rerun()
            except BackendError as error:
                st.error(str(error))
            finally:
                st.session_state["answer_in_flight"] = False
    finally:
        client.close()


if __name__ == "__main__":
    main()
