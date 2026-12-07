from pathlib import Path

import streamlit as st

IMAGES = Path(__file__).parent.parent / "images"

st.set_page_config(page_title="Our team | Blood Cell Detector", page_icon="🔬", layout="centered")
st.title("Our team")
st.write("The four students behind the Blood Cell Detector.")

team = {
    "Guilherme Pereira": "guilherme.jpg",
    "Diogo Casquinha": "diogo.jpg",
    "Gabriel Afonso": "gabriel.jpg",
    "Vicente Soares": "vicente.jpg",
}

for column, (name, photo) in zip(st.columns(len(team)), team.items()):
    column.image(IMAGES / photo, width=150)
    column.markdown(f"**{name}**")
