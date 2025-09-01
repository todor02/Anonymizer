#!/usr/bin/env python3
"""
Local Document Anonymizer Tool - MVP
Processes text, DOCX, and PDF files to mask/anonymize personal data locally.
No cloud services or API calls required.
"""

import argparse
import re
import json
import os
from pathlib import Path
from typing import Dict, List, Tuple
import logging

# Document processing libraries
try:
    from docx import Document
    from docx.shared import RGBColor
except ImportError:
    print("Warning: python-docx not installed. DOCX support disabled.")
    Document = None

try:
    import PyPDF2
    import pdfplumber
    from reportlab.lib.pagesizes import letter
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
except ImportError:
    print("Warning: PDF libraries not installed. PDF support disabled.")
    PyPDF2 = None

class AnonymizerConfig:
    """Configuration for anonymization rules"""
    
    def __init__(self, config_file: str = None):
        if config_file:
            try:
                self.rules = self._load_config(config_file)
            except Exception as e:
                print(f"[WARNING] Could not load config file {config_file}: {e}")
                print("[INFO] Falling back to default rules.")
                self.rules = self._load_default_rules()
        else:
            self.rules = self._load_default_rules()


    
    def _load_config(self, path: str) -> Dict[str, Dict]:
        """Load rules from a JSON config file"""
        config_path = Path(path).expanduser().resolve()
        if not config_path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Expect JSON to be just the rules dict, or wrap in "rules" key
        if isinstance(data, dict):
            return data
        else:
            raise ValueError(f"Invalid config format in {config_path}")



    def _load_default_rules(self) -> Dict[str, Dict]:
        """Default anonymization rules"""
        # Fallback default rules
        return {
            "credit_card": {
                "pattern": r'\b(?:\d{4}[-\s]?){3}\d{4}\b',
                "replacement": "[CARD_REDACTED]",
                "description": "Credit card numbers",
                "enabled": True
            },
            "phone": {
                "pattern": r'(\+?1[-.\s]?)?(\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}|\d{3}[-.\s]?\d{3}[-.\s]?\d{4})',
                "replacement": "[PHONE_REDACTED]",
                "enabled": True,
                "description": "Phone numbers (US format)",
                "type": "regex"
            },
            "email": {
                "pattern": r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
                "replacement": "[EMAIL_REDACTED]",
                "enabled": True,
                "description": "Email addresses",
                "type": "regex"
            },
            "ssn": {
                "pattern": r'\b\d{3}[-.]?\d{2}[-.]?\d{4}\b',
                "replacement": "[SSN_REDACTED]",
                "enabled": True,
                "description": "Social Security Numbers",
                "type": "regex"
            },
            "salary": {
                "pattern": r'\$\d{1,3}(?:,\d{3})*(?:\.\d{2})?\s*(?:annually|per year|/year)?',
                "replacement": "[SALARY_REDACTED]",
                "enabled": True,
                "description": "Salary amounts in text"
            },
            "address": {
                "pattern": r'\b\d+\s+[A-Za-z0-9\s]+(?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|Boulevard|Blvd|Way|Court|Ct)\b',
                "replacement": "[ADDRESS_REDACTED]",
                "enabled": True,
                "description": "Street addresses",
                "type": "regex"
            },
            "zip_code": {
                "pattern": r'\b\d{5}(?:-\d{4})?\b',
                "replacement": "[ZIP_REDACTED]",
                "enabled": True,
                "description": "ZIP codes",
                "type": "regex"
            },
            "ip_address": {
                "pattern": r'\b(?:\d{1,3}\.){3}\d{1,3}\b',
                "replacement": "[IP_REDACTED]",
                "enabled": True,
                "description": "IP addresses",
                "type": "regex"
            },
            # Safer, context-aware name detection (conservative by default)
            "person_name": {
                "type": "name_heuristic",
                "replacement": "[NAME_REDACTED]",
                "enabled": True,
                "mode": "conservative",  # conservative | aggressive
                "description": "Context-aware person name detection"
            }
        }
    
    def save_config(self, config_file: str):
        """Save current configuration to JSON file"""
        config = {"rules": self.rules}
        with open(config_file, 'w') as f:
            json.dump(config, f, indent=2)
    
    def get_active_rules(self) -> Dict[str, Dict]:
        """Get only enabled rules"""
        return {k: v for k, v in self.rules.items() if v.get("enabled", True)}


class DocumentAnonymizer:
    """Main anonymizer class"""
    
    def __init__(self, config: AnonymizerConfig):
        self.config = config
        self.anonymization_log = []
        # Common tokens that should NOT be treated as names
        self._name_stopwords = set([
            # months
            'January','February','March','April','May','June','July','August','September','October','November','December',
            # weekdays
            'Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday',
            # common nouns
            'Total','Summary','Balance','Invoice','Amount','Project','Report','Status','Task','Section','Chapter','Figure','Table','Appendix',
            'Street','Avenue','Road','Drive','Lane','Boulevard','Court','Way','Email','Phone','Address','City','State','Zip','Country',
            # states and misc
            'New','York','United','States','North','South','East','West','Mail','Server','Domain','Company','Department',
            # common words that might appear in titles
            'Detection','Test','Smart','Data','Document','File','Sample',
            # header and title words commonly mistaken as names
            'Information','Details','Contact','Personal','Emergency','Social','Security','Employee','Number',
            'Financial','Bank','Account','Annual','Salary','Marketing','Manager','Database','System',
            'Personnel','Confidential','Address','Current','Previous','Work','Driver','License',
            # ambiguous names (can be disabled if needed)
            # 'John','Adams'  # uncomment to exclude historical figures
        ])
        
        # These are used to reduce false positives in name detection
        self._title_patterns = [
            r'(?i)\bConfidential\s+Personnel\b',
            r'(?i)\bContact\s+Information\b',
            r'(?i)\bPersonal\s+Details\b',
            r'(?i)\bEmergency\s+Contact\b',
            r'(?i)\bAddress\s+Information\b',
            r'(?i)\bSocial\s+Security\b',
            r'(?i)\bEmployee\s+Number\b',
            r'(?i)\bEmployee\s+Database\b',
            r'(?i)\bFinancial\s+Details\b',
            r'(?i)\bBank\s+Account\b',
            r'(?i)\bAnnual\s+Salary\b',
            r'(?i)\bSystem\s+Information\b',
            r'(?i)\bMarketing\s+Manager\b',
        ]
        # Context keywords that indicate person reference nearby
        self._name_context_keywords = re.compile(
            r"(?i)(Name|Contact|Attn|Signed\s+by|Author|Reviewer|Prepared\s+by|Dear|Mr\.?|Ms\.?|Mrs\.?|Dr\.?|Prof\.?|Sir|Madam|Regards|Sincerely|CC|To|From)\s*"
        )
    
    def anonymize_text(self, text: str) -> Tuple[str, List[Dict]]:
        """Anonymize text content and return anonymized text with log"""
        anonymized_text = text
        replacements = []
        
        active_rules = self.config.get_active_rules()
        
        # First pass: apply regex-based rules
        for rule_name, rule_config in active_rules.items():
            if rule_config.get('type', 'regex') != 'regex':
                continue
            pattern = rule_config['pattern']
            replacement = rule_config['replacement']
            
            matches = list(re.finditer(pattern, anonymized_text, re.IGNORECASE))
            for match in matches:
                original = match.group()
                replacements.append({
                    'rule': rule_name,
                    'original': original,
                    'replacement': replacement,
                    'position': match.span()
                })
            
            anonymized_text = re.sub(pattern, replacement, anonymized_text, flags=re.IGNORECASE)
        
        # Second pass: apply heuristic name detection (optional)
        if 'person_name' in active_rules and active_rules['person_name'].get('enabled', True):
            name_cfg = active_rules['person_name']
            anonymized_text, name_repls = self._anonymize_person_names(anonymized_text, name_cfg)
            replacements.extend(name_repls)
        
        return anonymized_text, replacements
    
    def process_text_file(self, input_path: str, output_path: str) -> bool:
        """Process plain text file"""
        try:
            with open(input_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            anonymized_content, replacements = self.anonymize_text(content)
            self.anonymization_log.extend(replacements)
            
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(anonymized_content)
            
            return True
        except Exception as e:
            logging.error(f"Error processing text file: {e}")
            return False
    
    def process_docx_file(self, input_path: str, output_path: str) -> bool:
        """Process DOCX file"""
        if Document is None:
            logging.error("python-docx not installed. Cannot process DOCX files.")
            return False
        
        try:
            doc = Document(input_path)
            
            # Process paragraphs
            for paragraph in doc.paragraphs:
                if paragraph.text.strip():
                    anonymized_text, replacements = self.anonymize_text(paragraph.text)
                    self.anonymization_log.extend(replacements)
                    
                    # Clear existing runs and add anonymized text
                    paragraph.clear()
                    run = paragraph.add_run(anonymized_text)
            
            # Process tables
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        if cell.text.strip():
                            anonymized_text, replacements = self.anonymize_text(cell.text)
                            self.anonymization_log.extend(replacements)
                            
                            # Clear cell and add anonymized text
                            cell.text = anonymized_text
            
            doc.save(output_path)
            return True
        except Exception as e:
            logging.error(f"Error processing DOCX file: {e}")
            return False
    
    def process_pdf_file(self, input_path: str, output_path: str) -> bool:
        """Process PDF file (extract text, anonymize, preserving line structure and spacing, create new PDF)"""
        if PyPDF2 is None:
            logging.error("PDF libraries not installed. Cannot process PDF files.")
            return False
        
        try:
            # Extract text using pdfplumber
            text_content = ""
            with pdfplumber.open(input_path) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        # Keep line breaks
                        for line in page_text.splitlines():
                            text_content += line.rstrip() + "\n"

            # Anonymize extracted text
            anonymized_text, replacements = self.anonymize_text(text_content)
            self.anonymization_log.extend(replacements)


            doc = SimpleDocTemplate(output_path, pagesize=letter)
            styles = getSampleStyleSheet()
            story = []

            pre_style = ParagraphStyle(
                'pre',
                fontName='Courier',
                fontSize=10,
                leading=12,
                textColor=colors.black
            )

            # Add each line separately
            for line in anonymized_text.splitlines():
                if line.strip():  # skip empty lines
                    story.append(Paragraph(line, pre_style))
                    story.append(Spacer(1, 6))  # space between lines

            doc.build(story)

            return True
        except Exception as e:
            logging.error(f"Error processing PDF file: {e}")
            return False

    
    def process_file(self, input_path: str, output_path: str = None) -> bool:
        """Process file based on extension"""
        input_path = Path(input_path)
        
        if output_path is None:
            output_path = input_path.parent / f"{input_path.stem}_anonymized{input_path.suffix}"
        else:
            output_path = Path(output_path)
        
        # Clear log for new file
        self.anonymization_log = []
        
        extension = input_path.suffix.lower()
        
        if extension == '.txt':
            success = self.process_text_file(str(input_path), str(output_path))
        elif extension == '.docx':
            success = self.process_docx_file(str(input_path), str(output_path))
        elif extension == '.pdf':
            success = self.process_pdf_file(str(input_path), str(output_path))
        else:
            logging.error(f"Unsupported file type: {extension}")
            return False
        
        if success:
            self._save_anonymization_log(output_path)
            print(f"[OK] Processed: {input_path} -> {output_path}")
            print(f"  Found and anonymized {len(self.anonymization_log)} items")
        
        return success
    
    def _save_anonymization_log(self, output_path: Path):
        """Save anonymization log alongside the output file"""
        log_path = output_path.parent / f"{output_path.stem}_anonymization_log.json"
        with open(log_path, 'w') as f:
            json.dump(self.anonymization_log, f, indent=2)

    def _anonymize_person_names(self, text: str, cfg: Dict) -> Tuple[str, List[Dict]]:
        """Heuristic, context-aware person name anonymization.
        Modes:
          - conservative (default): only redact when context suggests a person
          - aggressive: redact any plausible First Last pattern not in stoplist
        """
        mode = cfg.get('mode', 'conservative')
        replacement = cfg.get('replacement', '[NAME_REDACTED]')

        # Candidate pattern: First Last with capitalization (but not all caps)
        candidate_re = re.compile(r'\b([A-Z][a-z]{1,20})\s+([A-Z][a-z]{1,20})\b')
        # Also match all caps names (for CV headers) - requires exactly 2 words to reduce false positives
        all_caps_re = re.compile(r'^\s*([A-Z]{2,20})\s+([A-Z]{2,20})\s*$')

        replacements: List[Dict] = []
        spans_to_replace: List[Tuple[int, int]] = []

        # Work line-by-line to make context checks easier
        lines = text.splitlines(keepends=True)
        offset = 0
        for line_idx, line in enumerate(lines):
            # Process normal capitalized names
            for m in candidate_re.finditer(line):
                first, last = m.group(1), m.group(2)
                full_name = f"{first} {last}"
                
                # Skip stopwords
                if first in self._name_stopwords or last in self._name_stopwords:
                    continue
                
                # Check if this matches any known title patterns
                is_title_pattern = False
                for pattern in self._title_patterns:
                    if re.search(pattern, full_name):
                        is_title_pattern = True
                        break
                if is_title_pattern:
                    continue
                
                # Exclude all-caps chunks (likely headers/acronyms) unless in header context
                if first.isupper() or last.isupper():
                    continue
                # Exclude if part of email/URL style
                around = line[max(0, m.start()-1):min(len(line), m.end()+1)]
                if '@' in around or '/' in around:
                    continue
                
                if self._should_anonymize_name(line, lines, line_idx, m, first, last, mode):
                    span_start = offset + m.start()
                    span_end = offset + m.end()
                    spans_to_replace.append((span_start, span_end))
                    replacements.append({
                        'rule': 'person_name',
                        'original': f"{first} {last}",
                        'replacement': replacement,
                        'position': (span_start, span_end)
                    })
            
            # Process all-caps names (CV headers)
            for m in all_caps_re.finditer(line):
                first, last = m.group(1), m.group(2)
                # Skip common all-caps words that aren't names
                common_caps_words = ['THE', 'AND', 'FOR', 'WITH', 'FROM', 'THAT', 'THIS', 'WILL', 'HAVE', 'BEEN', 'YOUR', 'WHAT', 'WHEN', 'WHERE', 'WHO', 'HOW', 'WHY']
                job_title_words = ['SOFTWARE', 'ENGINEER', 'DEVELOPER', 'PROGRAMMER', 'ANALYST', 'MANAGER', 'SENIOR', 'JUNIOR', 'LEAD', 'PRINCIPAL', 'CONSULTANT', 'SPECIALIST', 'COORDINATOR', 'DIRECTOR', 'EXECUTIVE']
                
                if first in common_caps_words or last in common_caps_words:
                    continue
                if first in job_title_words or last in job_title_words:
                    continue
                # Exclude if part of email/URL style
                around = line[max(0, m.start()-1):min(len(line), m.end()+1)]
                if '@' in around or '/' in around:
                    continue
                
                # All-caps names are only allowed in document headers (first 5 lines)
                if mode == 'conservative' and line_idx < 5 and self._looks_like_header_name(line, first, last):
                    span_start = offset + m.start()
                    span_end = offset + m.end()
                    spans_to_replace.append((span_start, span_end))
                    replacements.append({
                        'rule': 'person_name',
                        'original': f"{first} {last}",
                        'replacement': replacement,
                        'position': (span_start, span_end)
                    })
            
            offset += len(line)

        if not spans_to_replace:
            return text, replacements

        # This ensures that replacing earlier spans doesn't shift later indices
        spans_to_replace.sort(key=lambda x: x[0])
        new_text_parts = []
        last_index = 0
        for start, end in spans_to_replace:
            new_text_parts.append(text[last_index:start])
            new_text_parts.append(replacement)
            last_index = end
        new_text_parts.append(text[last_index:])
        new_text = ''.join(new_text_parts)
        # Restore original line breaks for any replaced header lines
        new_text = re.sub(r'(\[NAME_REDACTED\])([A-Z])', r'\1\n\2', new_text)

        return new_text, replacements
    
    def _looks_like_header_name(self, line: str, first: str, last: str) -> bool:
        """Check if a name appears to be in a document header (CV/resume context)"""
        line_stripped = line.strip()
        
        # Check if the line contains resume/CV indicators
        resume_indicators = [
            'SOFTWARE ENGINEER', 'DEVELOPER', 'PROGRAMMER', 'ANALYST', 'MANAGER',
            'ENGINEER', 'CONSULTANT', 'SPECIALIST', 'COORDINATOR', 'DIRECTOR',
            'LinkedIn', 'GitHub', '@', 'gmail', 'email', 'phone', 'resume', 'cv'
        ]
        
        # Check if line has typical resume structure patterns
        has_resume_indicators = any(indicator.lower() in line_stripped.lower() 
                                 for indicator in resume_indicators)
        
        # Check if the name appears to be standalone (likely a header)
        name_full = f"{first} {last}"
        words_in_line = line_stripped.split()
        
        # Allow if:
        # 1. Line has resume indicators (job title, contact info)
        # 2. Line is short and mostly contains the name
        # 3. Name appears to be in all caps or title case at start
        if has_resume_indicators:
            return True
        
        # Check if it's a standalone name line (common in CV headers)
        if len(words_in_line) <= 4 and name_full.upper() in line_stripped.upper():
            return True
            
        return False
    
    def _should_anonymize_name(self, line: str, lines: List[str], line_idx: int, match, first: str, last: str, mode: str) -> bool:
        """Check if a regular (non-all-caps) name should be anonymized"""
        if mode != 'conservative':
            return True  # In aggressive mode, anonymize all names not in stoplist
        
        # Check for context keywords before the name
        context_slice = line[:match.start()]
        
        # Special case: Name at beginning of line in document header (CV/resume context)
        if not context_slice.strip():
            # Allow names in first 5 lines of document that look like headers
            if line_idx < 5 and self._looks_like_header_name(line, first, last):
                return True
            else:
                return False
        
        # Check for context keywords (Name:, Dear, Mr., etc.)
        if self._name_context_keywords.search(context_slice):
            return True
        
        # Check for bullet points: "- John Smith" or "• John Smith"
        if re.search(r'\s*[-*•]\s*$', context_slice):
            return True
        
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Local Document Anonymizer Tool - Anonymize personal data in documents",
        epilog="""Examples:
            python anonymizer.py document.docx        # Creates document_anonymized.docx
            python anonymizer.py resume.pdf           # Creates resume_anonymized.pdf
            python anonymizer.py data.txt             # Creates data_anonymized.txt
            python anonymizer.py file.pdf -o safe.pdf # Custom output name
        """,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('input', nargs='?', help='Input file to anonymize (.txt, .docx, .pdf)')
    parser.add_argument('-o', '--output', help='Output file path (optional, defaults to INPUT_anonymized.EXT)')
    parser.add_argument('-c', '--config', help='Configuration file path', default=None)
    parser.add_argument('--create-config', help='Create default configuration file')
    parser.add_argument('--list-rules', action='store_true', help='List all anonymization rules')
    parser.add_argument('-v', '--verbose', action='store_true', help='Verbose logging')
    
    args = parser.parse_args()

    # Create default config if requested
    if args.create_config:
        config = AnonymizerConfig()
        config.save_config(args.create_config)
        print(f"[OK] Created default configuration: {args.create_config}")
        return
    
    # Load configuration
    config = AnonymizerConfig(args.config)
    
    # List rules if requested
    if args.list_rules:
        print("\nAvailable Anonymization Rules:")
        print("-" * 50)
        for rule_name, rule_config in config.rules.items():
            status = "[ON]" if rule_config.get('enabled', True) else "[OFF]"
            print(f"{status} {rule_name}: {rule_config['description']}")
            if 'pattern' in rule_config:
                print(f"    Pattern: {rule_config['pattern']}")
            elif rule_config.get('type') == 'name_heuristic':
                mode = rule_config.get('mode', 'conservative')
                print(f"    Method: Context-aware heuristic ({mode} mode)")
            print(f"    Replacement: {rule_config['replacement']}")
            print()
        return
    
    # Process file - check if input is required
    if not args.input:
        print("Error: Input file path is required when not using --list-rules or --create-config")
        parser.print_help()
        return 1
        
    if not os.path.exists(args.input):
        print(f"Error: Input file not found: {args.input}")
        return 1
    
    anonymizer = DocumentAnonymizer(config)
    success = anonymizer.process_file(args.input, args.output)
    
    if success:
        print("[SUCCESS] Anonymization completed successfully!")
        if anonymizer.anonymization_log:
            print(f"  Check the _anonymization_log.json file for details of what was changed.")
        return 0
    else:
        print("[FAILED] Anonymization failed!")
        return 1


if __name__ == "__main__":
    exit(main())
