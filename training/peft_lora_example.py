# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import json
from pathlib import Path

from datasets import Dataset
from peft import LoraConfig, get_peft_model
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    Trainer,
    TrainingArguments,
)

BASE_MODEL = "Qwen/Qwen3-1.7B"
DATASET_PATH = Path(__file__).resolve().parent / "sample_dataset.jsonl"
OUTPUT_DIR = Path(__file__).resolve().parent / "output" / "qwen3-1.7b-peft-qlora"


def load_rows() -> Dataset:
    rows: list[dict[str, object]] = []
    with DATASET_PATH.open(encoding="utf-8") as source:
        for line in source:
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            messages = record["messages"]
            prompt_parts = [f"{message['role']}: {message['content']}" for message in messages[:-1]]
            rows.append(
                {
                    "prompt": "\n".join(prompt_parts) + "\nassistant:",
                    "completion": messages[-1]["content"],
                }
            )
    return Dataset.from_list(rows)


def tokenize(example: dict[str, str], tokenizer, max_length: int) -> dict[str, list[int]]:
    prompt_ids = tokenizer(example["prompt"], add_special_tokens=False)["input_ids"]
    completion_ids = tokenizer(
        example["completion"] + tokenizer.eos_token, add_special_tokens=False
    )["input_ids"]
    input_ids = (prompt_ids + completion_ids)[:max_length]
    labels = ([-100] * len(prompt_ids) + completion_ids)[:max_length]
    return {
        "input_ids": input_ids,
        "attention_mask": [1] * len(input_ids),
        "labels": labels,
    }


def main() -> None:
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    quantization = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype="bfloat16",
    )
    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL,
        quantization_config=quantization,
        device_map="auto",
    )
    model = get_peft_model(
        model,
        LoraConfig(
            r=16,
            lora_alpha=32,
            lora_dropout=0.05,
            bias="none",
            task_type="CAUSAL_LM",
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
        ),
    )
    dataset = (
        load_rows()
        .map(lambda example: tokenize(example, tokenizer, max_length=2048))
        .remove_columns(["prompt", "completion"])
    )
    trainer = Trainer(
        model=model,
        train_dataset=dataset,
        args=TrainingArguments(
            output_dir=str(OUTPUT_DIR),
            per_device_train_batch_size=1,
            gradient_accumulation_steps=8,
            learning_rate=1e-4,
            num_train_epochs=1,
            logging_steps=10,
            save_steps=100,
            report_to="none",
            bf16=True,
        ),
    )
    trainer.train()
    model.save_pretrained(str(OUTPUT_DIR))
    tokenizer.save_pretrained(str(OUTPUT_DIR))


if __name__ == "__main__":
    main()
