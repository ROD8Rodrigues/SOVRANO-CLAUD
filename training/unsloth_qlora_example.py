# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import json
from pathlib import Path

from datasets import Dataset
from trl import SFTConfig, SFTTrainer
from unsloth import FastLanguageModel

BASE_MODEL = "Qwen/Qwen3-1.7B"
DATASET_PATH = Path(__file__).resolve().parent / "sample_dataset.jsonl"
OUTPUT_DIR = Path(__file__).resolve().parent / "output" / "qwen3-1.7b-unsloth-qlora"
MAX_SEQ_LENGTH = 2048


def load_dataset_example() -> Dataset:
    rows: list[dict[str, list[dict[str, str]]]] = []
    with DATASET_PATH.open(encoding="utf-8") as source:
        for line in source:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return Dataset.from_list(rows)


def main() -> None:
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=BASE_MODEL,
        max_seq_length=MAX_SEQ_LENGTH,
        load_in_4bit=True,
        dtype=None,
    )
    model = FastLanguageModel.get_peft_model(
        model,
        r=16,
        lora_alpha=32,
        lora_dropout=0.05,
        target_modules="all-linear",
        use_gradient_checkpointing="unsloth",
        random_state=42,
    )
    dataset = load_dataset_example()
    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        train_dataset=dataset,
        args=SFTConfig(
            output_dir=str(OUTPUT_DIR),
            max_seq_length=MAX_SEQ_LENGTH,
            per_device_train_batch_size=1,
            gradient_accumulation_steps=8,
            learning_rate=1e-4,
            num_train_epochs=1,
            logging_steps=10,
            save_steps=100,
            report_to="none",
            bf16=True,
            dataset_text_field="messages",
        ),
    )
    trainer.train()
    model.save_pretrained(str(OUTPUT_DIR))
    tokenizer.save_pretrained(str(OUTPUT_DIR))


if __name__ == "__main__":
    main()
