###############################################################
# join function
###############################################################

P_JF_Template = """
Write a Python function **run** that returns the final result using `return`.The function takes the following inputs: {parameter_description}.{behavior_description}
"""

P_JF_FRI_Template = """
Write a Python function **run** that returns the final result using `return`.The function takes the following inputs: {parameter_description}.{behavior_description}.Your response should be wrapped in a Python code block, starting with ```python and ending with ```.
"""

P_M_Template_runtime_error = """
The following Python program produces a runtime error.
Program: {function_code}
Error message: {error_msg}
Please identify and fix the bugs so that the program runs correctly. 
"""

# P_M_Template_misleading_behavior = """
# The following Python program runs without crashing, but its output is incorrect.
# Program: {function_code}
# Error message: {error_msg}
# Please identify and fix the logical mistakes so that the program produces the correct output.
# """

P_M_Template_misleading_behavior = """
Fix the logical errors in this Python program.

Program: {function_code}Issue: {error_msg}
"""

###############################################################
# idf-odf
###############################################################

# P_IDF_Template = """Please provide a function for the {device} device to {description}. It will run on a {environment}. The function must be named `IDF_function`. The function must return values with dtype: {dtype} and valid ranges: {range}. Clearly separate a 'global variables' section and a 'function' section."""

# P_ODF_Template = """Provide a function that instructs the {device} device to {description}. It will run on {environment}. The function must be named `ODF_function`. The function must accept inputs with dtype: {dtype} and valid ranges: {range}. Return None if nothing is required. Clearly separate a 'global variables' section and a 'function' section."""
