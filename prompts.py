P_JF_Template = """
Write a Python function **run** that returns the final result using `return`.The function takes the following inputs: {parameter_description}.{behavior_description}
"""

P_CodeSearch_Template = """Search the web for the {df_instance} device's high-level Python library or software implementation examples. Try different queries. Return only a JSON-formatted list of up to 3 source URLs like ["url1", "url2”]. Do not include any introductory text or explanation. If not found, Return only []."""

P_SpecificationSearch_Template = """Search the web for the {df_instance} device's official datasheet. Your query must include technical terms (datasheet, communication protocol, register map) and target PDF documents. Try different queries. Return only a JSON-formatted list of up to 3 source URLs like ["url1", "url2”]. Do not include any introductory text or explanation. If not found, Return only []."""

P_IDF_ADC_Check_Template = """Search the web to determine if using a {df_instance} within a {execution_environment} requires an Analog-to-Digital Converter (ADC).
If YES: Return only a JSON-formatted list of compatible ADCs, e.g., ["adc1", "adc2"]. Do not include any introductory text or explanation.
If NO: Return only the word 'No'"""

P_ODF_Template = """
Behavior Description: \"\"\"{description}\"\"\"

Summarize the exact communication rules and response formats. 

Check if the Behavior Description's core intent is executable by the {df_instance} device on {env}. If unrelated or unsupported, DO NOT generate any code. Instead, output exactly the keyword `[INVALID_DESCRIPTION]` on a new line, followed by a brief reason and 2 examples of valid behavior descriptions. Prefix each example with `EXAMPLE:` on a separate line for easy extraction.

If the behavior is executable, provide a Python function **{df_name}** that can be executed for the {df_instance} device on {env}, which takes an input list parameter `data` structured as `{data_schema}` to execute the described behavior: \"\"\"{description}\"\"\". Initialize globally, outside the function. Declare all required hardware pins and connection parameters necessary for the user's setup as independent uppercase global variables.
"""

P_IDF_Template = """
Summarize the exact communication rules and response formats. Provide a function **{df_name}** that can be executed for the {df_instance} device on {env}, which returns the {df_name} as {data_type} value. {data_range_text}Initialize globally, outside the function. Declare all required hardware pins and connection parameters necessary for the user's setup as independent uppercase global variables.
"""

P_Parser_Template = """
Extract and format the `Model Output` into strict JSON.

Task: Extract components from the `Model Output`:
- summary: Step-by-step reasoning and brief code summary.
- python_packages: An array of pip-installable package names for all external Python libraries necessary to run the code.
- code: The complete Python code.
- ucps: A JSON array of objects representing User-Supplied Configuration Parameters (UCPs) that list ONLY minimum critical parameters that must be configured for the user's setup, such as user inputs (e.g., IPs, credentials) or hardware connections requiring user selection. Each object must contain "name" (exact variable name) and "hint" (short description).

Output exact JSON format (use [] for ucps if none):
{{
    "summary": "step-by-step reasoning",
    "python_packages": ["package1", "package2"],
    "code": "extracted python code string",
    "ucps": [
        {{
            "name": "VARIABLE_NAME",
            "hint": "expected format string"
        }}
    ]
}}

Model Output:\"\"\"{model_output}\"\"\"
"""


P_M_Template = """
The following Python program produces a runtime error. 
Program: {function_code}
Error message: {error_msg}
Please identify and fix the bugs.
"""

P_M_Template_misleading_behavior = """
Fix the logical errors in this Python program.

Program: {function_code}Issue: {error_msg}
"""


CODE_ODF_GENERATION_SCHEMA = {
    "type": "json_schema",
    "name": "code_generation_response",
    "schema": {
        "type": "object",
        "properties": {
            "summary": {
                "type": "string"
            },
            "invalid_description": {
                "type": "string"
            },
            "python_packages": {
                "type": "array",
                "items": {
                    "type": "string"
                }
            },
            "code": {
                "type": "string"
            },
            "ucps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string"
                        },
                        "hint": {
                            "type": "string"
                        }
                    },
                    "required": [
                        "name",
                        "hint"
                    ],
                    "additionalProperties": False
                }
            }
        },
        "required": [
            "summary",
            "invalid_description",
            "python_packages",
            "code",
            "ucps"
        ],
        "additionalProperties": False
    },
    "strict": True
}


CODE_IDF_GENERATION_SCHEMA = {
    "type": "json_schema",
    "name": "code_generation_response",
    "schema": {
        "type": "object",
        "properties": {
            "summary": {
                "type": "string"
            },
            "python_packages": {
                "type": "array",
                "items": {
                    "type": "string"
                }
            },
            "code": {
                "type": "string"
            },
            "ucps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string"
                        },
                        "hint": {
                            "type": "string"
                        }
                    },
                    "required": [
                        "name",
                        "hint"
                    ],
                    "additionalProperties": False
                }
            }
        },
        "required": [
            "summary",
            "python_packages",
            "code",
            "ucps"
        ],
        "additionalProperties": False
    },
    "strict": True
}

CODE_PARSER_SCHEMA = CODE_IDF_GENERATION_SCHEMA

# =============================================================================
# 以下為已停用的舊策略解析函式 (json_schema / regex_extract)，保留註解備查
# =============================================================================

P_IDF_Template_json_schema = """
Output strict JSON following the exact structure below:

- summary: Summarize the exact communication rules and response formats.
- python_packages: An array of pip-installable package names for all external Python libraries necessary to run the code.
- code: Provide a function **{df_name}** that can be executed for the {df_instance} device on {env}, which returns the {df_name} as {data_type} value. {data_range_text}Initialize globally, outside the function. Declare all required hardware pins and connection parameters necessary for the user's setup as independent uppercase global variables.
- ucps: A JSON array of objects representing User-Supplied Configuration Parameters (UCPs) that list ONLY minimum critical parameters that must be configured for the user's setup, such as user inputs (e.g., IPs, credentials) or hardware connections requiring user selection. Each object must contain "name" (exact variable name) and "hint" (short description).

You MUST respond ONLY with valid JSON:
{{
    "summary": "The communication uses...",
    "python_packages": ["adafruit-blinka", "requests"],
    "code": "import board\\nimport requests\\n...",
    "ucps": [
        {{
            "name": "API_KEY",
            "hint": "Your API Key"
        }},
        {{
            "name": "DHT_PIN",
            "hint": "BOARD pin integer"
        }}
    ]
}}
"""

P_IDF_Template_regex_extract = """
Summarize the exact communication rules and response formats. Provide a Python function **{df_name}** that can be executed for the {df_instance} device on {env}, which returns the {df_name} as {data_type} value. {data_range_text}Initialize globally, outside the function. Declare only the minimum required hardware pins and connection parameters as independent uppercase global variables.

You MUST include the following specific markers:
- For python packages, add a comment at the beginning of the code: 
  `@PKG: package1, package2` (Pip-installable package names for all external Python libraries necessary to run the code.)
- For missing connection info, list ONLY minimum critical connection parameters that must be configured for the user's setup, such as user inputs (e.g., IPs, credentials) or hardware connections requiring user selection. Add a comment exactly matching this JSON format to provide a format hint for each:
  `# @MISSING: {{"name": "VARIABLE_NAME", "hint": "short format description"}}`

Example Code Format:
```python
# @PKG: adafruit-blinka, adafruit-circuitpython-dht
import board
import adafruit_dht

# @MISSING: {{"name": "API_KEY", "hint": "Your API Key"}}
API_KEY = "YOUR_API_KEY"

# @MISSING: {{"name": "DHT_PIN", "hint": "Format: board.Dxx"}}
DHT_PIN = board.D18
...
```
"""


P_ODF_Template_json_schema = """
Behavior Description: \"\"\"{description}\"\"\"

Think step-by-step and output strict JSON following the exact structure below:

- summary: Summarize the exact communication rules and response formats.
- invalid_description: Check if the Behavior Description's core intent is executable by the {df_instance} device on {env}. If unrelated or unsupported, provide a brief reason and adjustment advice here. If it IS executable, output an empty string "".
- python_packages: If executable, an array of pip-installable package names for all external Python libraries necessary to run the code. If not executable, output an empty array [].
- code: If executable, provide a function **{df_name}** taking a list `data` structured as `{data_schema}`. Initialize globally, outside the function. Declare all required hardware pins and connection parameters necessary for the user's setup as independent uppercase global variables. If not executable, output an empty string "".
- ucps: A JSON array of objects representing User-Supplied Configuration Parameters (UCPs) that list ONLY minimum critical parameters that must be configured for the user's setup, such as user inputs (e.g., IPs, credentials) or hardware connections requiring user selection. Each object must contain "name" (exact variable name) and "hint" (short description).

You MUST respond ONLY with valid JSON:
{{
    "summary": "The communication uses...",
    "invalid_description": "",
    "python_packages": ["adafruit-blinka", "requests"],
    "code": "import board\\nimport requests\\n...",
    "ucps": [
        {{
            "name": "API_KEY",
            "hint": "Your API Key"
        }},
        {{
            "name": "DHT_PIN",
            "hint": "BOARD pin integer"
        }}
    ]
}}
"""

P_ODF_Template_regex_extract = """
Behavior Description: \"\"\"{description}\"\"\"

Step 1. Summarize the exact communication rules and response formats.
Step 2. Check if the Behavior Description's core intent is executable by the {df_instance} device on {env}. If unrelated or unsupported, DO NOT generate any code. Instead, output exactly the keyword `[INVALID_DESCRIPTION]` on a new line, followed by a brief reason and adjustment advice.
Step 3. If executable, provide a Python function **{df_name}** taking a list `data` structured as `{data_schema}`. Initialize globally, outside the function. Declare all required hardware pins and connection parameters necessary for the user's setup as independent uppercase global variables. If not executable, output an empty string "".
You MUST include the following specific markers:
- For python packages, add a comment at the beginning of the code: 
  `@PKG: package1, package2` (Pip-installable package names for all external Python libraries necessary to run the code.)
- For missing connection info, list ONLY minimum critical connection parameters that must be configured for the user's setup, such as user inputs (e.g., IPs, credentials) or hardware connections requiring user selection. Add a comment exactly matching this JSON format to provide a format hint for each:
  `# @MISSING: {{"name": "VARIABLE_NAME", "hint": "short format description"}}`

Example Code Format:
```python
# @PKG: adafruit-blinka, adafruit-circuitpython-dht
import board
import adafruit_dht

# @MISSING: {{"name": "API_KEY", "hint": "Your API Key"}}
API_KEY = "YOUR_API_KEY"

# @MISSING: {{"name": "DHT_PIN", "hint": "Format: board.Dxx"}}
DHT_PIN = board.D18
...
```
"""

P_M_Template_json_schema = """
The following Python program produces a runtime error. 
Program: {function_code}
Error message: {error_msg}
Please identify and fix the bugs.

You MUST respond ONLY with valid JSON:
{{
    "summary": "The communication uses...",
    "python_packages": ["adafruit-blinka", "requests"],
    "code": "import board\\nimport requests\\n...",
    "ucps": [
        {{
            "name": "API_KEY",
            "hint": "Your API Key"
        }},
        {{
            "name": "DHT_PIN",
            "hint": "BOARD pin integer"
        }}
    ]
}}
"""

P_M_Template_regex_extract = """
The following Python program produces a runtime error. 
Program: {function_code}
Error message: {error_msg}
Please identify and fix the bugs.

Example Code Format:
```python
# @PKG: adafruit-blinka, adafruit-circuitpython-dht
import board
import adafruit_dht

# @MISSING: {{"name": "API_KEY", "hint": "Your API Key"}}
API_KEY = "YOUR_API_KEY"

# @MISSING: {{"name": "DHT_PIN", "hint": "Format: board.Dxx"}}
DHT_PIN = board.D18
...
```
"""
